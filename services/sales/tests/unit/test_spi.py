import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from gnango_kernel.clock import FixedClock
from gnango_kernel.ids import new_id
from gnango_web.errors import UpstreamError
from sales.application import orders as od
from sales.application import projections as pj
from sales.application.spi_events import HandleSpiNotification
from sales.domain.model import Channel, DeliveryAddress, OrderStatus, PaymentMethod, PaymentStatus
from sales.infrastructure.memory import InMemorySalesUow
from sales.infrastructure.spi import (
    SpiGateway,
    parse_notification,
    parse_reference,
    reference_of,
    verify_signature,
)
from sales.infrastructure.stripe import RoutingGateway

SHOP, PRODUCT, VARIANT = new_id(), new_id(), new_id()
ADDRESS = DeliveryAddress.of(line="Rue 10, Médina", city="Dakar", country="SN")
MERCHANT = "SN-MERCH-0042"
NOW = datetime(2026, 12, 12, 9, tzinfo=UTC)
CLOCK = FixedClock(NOW)
SECRET = "spi-webhook-secret"


def event(type_, data, subject=None):
    return {
        "id": str(new_id()),
        "type": type_,
        "shopid": str(SHOP),
        "subject": str(subject or SHOP),
        "aggregateversion": 1,
        "data": data,
    }


class FakeParticipant:
    """The participant's side: an OAuth token endpoint and a payment-request endpoint."""

    def __init__(self, status=200):
        self.status, self.requests = status, []

    def client(self):
        def handler(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            if request.url.path.endswith("/oauth/token"):
                return httpx.Response(200, json={"access_token": "tok-1", "expires_in": 600})
            if self.status >= 400:
                return httpx.Response(self.status, json={"message": "nope"})
            return httpx.Response(
                200,
                json={
                    "id": "pr-123",
                    "payment_url": "https://pay.participant.example/pr-123",
                    "qr_payload": "000201SPI…",
                },
            )

        return httpx.Client(transport=httpx.MockTransport(handler))


def spi_gateway(api):
    return RoutingGateway(
        {
            PaymentMethod.SPI: SpiGateway(
                api_url="https://spi-participant.example/api/v1",
                token_url="https://spi-participant.example/oauth/token",
                client_id="gnango",
                client_secret="s3cret",
                participant_code="GNANGO-PSP",
                client=api.client,
                clock=lambda: 1_800_000_000,
            )
        }
    )


@pytest.fixture
def uow():
    uow = InMemorySalesUow()
    pj.OnShopChanged(uow)(
        event(
            "account.shop.updated.v1",
            {"name": "Boutique Awa", "currency": "XOF", "country": "SN", "market": "uemoa"},
        )
    )
    pj.OnSubscriptionChanged(uow)(
        event(
            "account.subscription.changed.v1",
            {"status": "active", "features": ["payments.spi"], "spi_merchant_id": MERCHANT},
        )
    )
    pj.OnProductChanged(uow)(
        event(
            "catalog.product.created.v1",
            {"name": "Wax", "images": [],
             "variants": [{"variant_id": str(VARIANT), "attributes": {},
                           "prices": [{"amount": 15000, "currency": "XOF"}]}]},
            subject=PRODUCT,
        )
    )  # fmt: skip
    pj.OnStockChanged(uow)(
        event(
            "inventory.stock.changed.v1",
            {"variant_id": str(VARIANT), "location_id": str(new_id()), "available": 9},
        )
    )
    return uow


def pay(uow, api):
    gw = spi_gateway(api)
    order = od.PlaceOrder(uow, gw, CLOCK)(
        SHOP, variant_id=VARIANT, quantity=2, phone="+221771234567", name="Awa",
        channel=Channel.WHATSAPP, social_handle=None, campaign_id=None, delivery=ADDRESS,
    )  # fmt: skip
    pj.OnReservation(uow)(
        event(
            "inventory.reservation.held.v1",
            {"reference": str(order.id), "expires_at": (NOW + timedelta(minutes=20)).isoformat()},
        )
    )
    return order, od.StartPayment(uow, gw, CLOCK)(order.token, PaymentMethod.SPI)


def handler(uow):
    return HandleSpiNotification(uow, od.ConfirmPayment(uow, CLOCK), parse_notification, parse_reference)


def notification(payment, **over):
    return {
        "id": "pr-123",
        "reference": reference_of(payment),
        "status": "paid",
        "amount": 30000,
        "currency": "XOF",
        "beneficiary": MERCHANT,
    } | over


def test_a_payment_request_is_created_for_the_shops_beneficiary_with_a_cached_token(uow):
    api = FakeParticipant()
    order, payment = pay(uow, api)
    token_call, request = api.requests
    assert token_call.url.path == "/oauth/token" and b"client_credentials" in token_call.content
    assert (
        request.headers["authorization"] == "Bearer tok-1"
        and request.headers["idempotency-key"] == f"spi-{payment.id}"
    )
    body = json.loads(request.content)
    assert body["beneficiary"] == MERCHANT and body["amount"] == 30000 and body["currency"] == "XOF"
    assert body["participant_code"] == "GNANGO-PSP" and body["reference"] == reference_of(payment)
    assert (payment.provider_ref, payment.checkout_url) == (
        "pr-123",
        "https://pay.participant.example/pr-123",
    )
    assert payment.qr_payload == "000201SPI…"  # the QR carries the participant's payload, not our page
    assert od.GetPaymentQrTarget(uow)(order.token, payment.id) == "000201SPI…"
    assert parse_reference(reference_of(payment)) == (SHOP, payment.id)


def test_the_participant_refusing_or_down_is_a_clean_502_and_nothing_is_stored(uow):
    with pytest.raises(UpstreamError):
        pay(uow, FakeParticipant(status=500))
    assert [e for e in uow.published if e.TYPE.startswith("sales.payment")] == []


def test_a_signed_paid_notification_confirms_once_and_a_failed_one_reopens_payment(uow):
    order, payment = pay(uow, FakeParticipant())
    handle = handler(uow)
    assert handle(notification(payment)) == "confirmed"
    assert handle(notification(payment)) == "already"  # the participant retries
    view = od.GetPublicOrder(uow, spi_gateway(FakeParticipant()), CLOCK)(order.token)
    assert view.order.status is OrderStatus.PAID and view.payments[0].status is PaymentStatus.CONFIRMED

    order2, payment2 = pay(uow, FakeParticipant())
    assert handle(notification(payment2, status="expired")) == "failed"
    assert (
        od.GetPublicOrder(uow, spi_gateway(FakeParticipant()), CLOCK)(order2.token).payments[0].status
        is PaymentStatus.FAILED
    )


@pytest.mark.parametrize(
    "tamper",
    [
        {"id": "pr-other"},
        {"beneficiary": "SN-MERCH-9999"},
        {"amount": 100},
        {"currency": "EUR"},
        {"reference": "zz"},
        {"status": "pending"},
    ],
)
def test_a_notification_that_does_not_match_what_gnango_created_is_ignored(uow, tamper):
    order, payment = pay(uow, FakeParticipant())
    assert handler(uow)(notification(payment, **tamper)) == "ignored"
    assert (
        od.GetPublicOrder(uow, spi_gateway(FakeParticipant()), CLOCK)(order.token).order.status
        is not OrderStatus.PAID
    )


def test_the_signature_is_an_hmac_of_the_raw_body():
    payload = b'{"id":"pr-1"}'
    good = hmac.new(SECRET.encode(), payload, hashlib.sha256).hexdigest()
    assert verify_signature(payload, good, SECRET) and verify_signature(payload, good.upper(), SECRET)
    assert not verify_signature(payload + b" ", good, SECRET) and not verify_signature(payload, "", SECRET)
    assert not verify_signature(payload, good, "other")


def test_the_wallet_payer_is_learned_by_the_customer_book(uow):
    _, payment = pay(uow, FakeParticipant())
    payer = {"name": "Awa Diop", "email": "awa@example.sn", "country": "sn", "city": "Dakar"}
    assert handler(uow)(notification(payment, payer=payer)) == "confirmed"
    with uow(SHOP) as u:
        customer = u.customers.by_phone("+221771234567")
        assert len(u.customers.search(q=None, after=None, limit=50)) == 1
    assert (customer.email, customer.country, customer.city) == ("awa@example.sn", "SN", "Dakar")
    assert customer.name == "Awa"  # what the shop already knew is kept
