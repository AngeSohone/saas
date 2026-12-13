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
from sales.application.stripe_events import HandleStripeEvent
from sales.domain.model import Channel, DeliveryAddress, OrderStatus, PaymentMethod, PaymentStatus
from sales.infrastructure.memory import InMemorySalesUow
from sales.infrastructure.stripe import RoutingGateway, StripeGateway, verify_signature

SHOP, PRODUCT, VARIANT = new_id(), new_id(), new_id()
ADDRESS = DeliveryAddress.of(line="Rue 10, Médina", city="Dakar", country="SN")
ACCOUNT = "acct_1A2b3C4d5E"
NOW = datetime(2026, 12, 12, 9, tzinfo=UTC)
CLOCK = FixedClock(NOW)
SECRET = "whsec_test"


def event(type_, data, subject=None, version=1):
    return {
        "id": str(new_id()),
        "type": type_,
        "shopid": str(SHOP),
        "subject": str(subject or SHOP),
        "aggregateversion": version,
        "data": data,
    }


class FakeStripe:
    """The API side: records requests, answers like Checkout Sessions."""

    def __init__(self, status=200):
        self.requests: list[httpx.Request] = []
        self.status = status

    def client(self):
        def handler(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            if self.status >= 400:
                return httpx.Response(self.status, json={"error": {"message": "No such account"}})
            return httpx.Response(
                200, json={"id": "cs_test_123", "url": "https://checkout.stripe.com/c/pay/cs_test_123"}
            )

        return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.fixture
def uow():
    uow = InMemorySalesUow()
    pj.OnShopChanged(uow)(
        event(
            "account.shop.updated.v1",
            {"name": "Boutique Claire", "currency": "EUR", "country": "FR", "market": "europe"},
        )
    )
    pj.OnSubscriptionChanged(uow)(
        event(
            "account.subscription.changed.v1",
            {"status": "active", "features": ["payments.stripe"], "stripe_account_id": ACCOUNT},
        )
    )
    pj.OnProductChanged(uow)(
        event(
            "catalog.product.created.v1",
            {"name": "Écharpe", "images": [],
             "variants": [{"variant_id": str(VARIANT), "attributes": {},
                           "prices": [{"amount": 2500, "currency": "EUR"}]}]},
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


def gateway(api):
    return RoutingGateway(
        {
            PaymentMethod.CARD: StripeGateway(
                "sk_test_x", "https://app.test", client=api.client, clock=lambda: 1_800_000_000
            )
        }
    )


def pay(uow, api):
    gw = gateway(api)
    order = od.PlaceOrder(uow, gw, CLOCK)(
        SHOP, variant_id=VARIANT, quantity=2, phone="+33612345678", name="Claire",
        channel=Channel.FACEBOOK, social_handle="claire", campaign_id=None, delivery=ADDRESS,
        email="buyer@example.eu",
    )  # fmt: skip
    pj.OnReservation(uow)(
        event(
            "inventory.reservation.held.v1",
            {"reference": str(order.id), "expires_at": (NOW + timedelta(minutes=20)).isoformat()},
        )
    )
    payment = od.StartPayment(uow, gw, CLOCK)(order.token, PaymentMethod.CARD)
    return order, payment


def session(payment, **over):
    base = {
        "id": "cs_test_123",
        "payment_status": "paid",
        "amount_total": 5000,
        "currency": "eur",
        "metadata": {"payment_id": str(payment.id), "shop_id": str(SHOP)},
    }
    return base | over


def webhook(type_, payment, account=ACCOUNT, **over):
    return {"id": "evt_1", "type": type_, "account": account, "data": {"object": session(payment, **over)}}


def test_the_checkout_is_created_on_the_shops_connected_account(uow):
    api = FakeStripe()
    order, payment = pay(uow, api)
    [request] = api.requests
    assert (
        request.headers["stripe-account"] == ACCOUNT
        and request.headers["authorization"] == "Bearer sk_test_x"
    )
    assert request.headers["idempotency-key"] == f"checkout-{payment.id}"
    form = dict(x.split("=", 1) for x in request.content.decode().split("&"))
    assert form["mode"] == "payment" and form["line_items%5B0%5D%5Bprice_data%5D%5Bunit_amount%5D"] == "5000"
    assert form["line_items%5B0%5D%5Bprice_data%5D%5Bcurrency%5D"] == "eur"
    assert form["metadata%5Bpayment_id%5D"] == str(payment.id)
    assert form["expires_at"] == str(1_800_000_000 + 1800)
    assert payment.provider_ref == "cs_test_123" and payment.checkout_url.startswith(
        "https://checkout.stripe.com/"
    )
    assert (
        od.StartPayment(uow, gateway(api), CLOCK)(order.token, PaymentMethod.CARD).id == payment.id
    )  # one checkout
    assert len(api.requests) == 1


def test_stripe_refusing_or_down_is_a_clean_502_error_and_nothing_is_stored(uow):
    api = FakeStripe(status=400)
    with pytest.raises(UpstreamError):
        pay(uow, api)
    assert [e for e in uow.published if e.TYPE.startswith("sales.payment")] == []  # no half-created payment


def test_a_signed_completed_session_confirms_the_payment_once(uow):
    order, payment = pay(uow, FakeStripe())
    handle = HandleStripeEvent(uow, od.ConfirmPayment(uow, CLOCK))
    assert handle(webhook("checkout.session.completed", payment)) == "confirmed"
    assert handle(webhook("checkout.session.completed", payment)) == "already"  # Stripe retries
    view = od.GetPublicOrder(uow, gateway(FakeStripe()), CLOCK)(order.token)
    assert view.order.status is OrderStatus.PAID and view.payments[0].status is PaymentStatus.CONFIRMED


@pytest.mark.parametrize(
    "tamper",
    [
        {"account": "acct_someoneelse"},  # another shop's connected account
        {"id": "cs_other"},  # not the session we created
        {"amount_total": 100},  # not the amount
        {"currency": "usd"},
        {"metadata": {"payment_id": "nope", "shop_id": str(SHOP)}},
    ],
)
def test_an_event_that_does_not_match_what_gnango_created_is_ignored(uow, tamper):
    order, payment = pay(uow, FakeStripe())
    event_ = webhook("checkout.session.completed", payment)
    if "account" in tamper:
        event_["account"] = tamper["account"]
    else:
        event_["data"]["object"] |= tamper
    assert HandleStripeEvent(uow, od.ConfirmPayment(uow, CLOCK))(event_) == "ignored"
    view = od.GetPublicOrder(uow, gateway(FakeStripe()), CLOCK)(order.token)
    assert view.order.status is not OrderStatus.PAID


def test_asynchronous_methods_wait_for_their_final_event_and_failures_reopen_payment(uow):
    order, payment = pay(uow, FakeStripe())
    handle = HandleStripeEvent(uow, od.ConfirmPayment(uow, CLOCK))
    assert handle(webhook("checkout.session.completed", payment, payment_status="unpaid")) == "waiting"
    assert handle(webhook("checkout.session.async_payment_failed", payment)) == "failed"
    view = od.GetPublicOrder(uow, gateway(FakeStripe()), CLOCK)(order.token)
    assert view.payments[0].status is PaymentStatus.FAILED and view.order.status is not OrderStatus.PAID
    assert handle({"type": "charge.refunded", "data": {"object": {}}}) == "ignored"


def sign(payload: bytes, stamp: int, secret=SECRET) -> str:
    mac = hmac.new(secret.encode(), f"{stamp}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={stamp},v1={mac}"


def test_the_webhook_signature_is_checked_with_a_tolerance():
    payload = json.dumps({"id": "evt"}).encode()
    stamp = 1_800_000_000
    assert verify_signature(payload, sign(payload, stamp), SECRET, now=stamp + 10)
    assert not verify_signature(payload, sign(payload, stamp), SECRET, now=stamp + 301)  # replayed later
    assert not verify_signature(payload + b" ", sign(payload, stamp), SECRET, now=stamp)  # body altered
    assert not verify_signature(payload, sign(payload, stamp, "other"), SECRET, now=stamp)
    assert not verify_signature(payload, "", SECRET, now=stamp) and not verify_signature(
        payload, "t=x,v1=y", SECRET
    )
    both = f"{sign(payload, stamp)},v1={'0' * 64}"  # Stripe may send several v1 during a secret rotation
    assert verify_signature(payload, both, SECRET, now=stamp)


def _customer(uow, phone):
    with uow(SHOP) as u:
        return u.customers.by_phone(phone)


def test_the_card_payer_enriches_the_customer_without_creating_another_or_overwriting(uow):
    _, payment = pay(uow, FakeStripe())
    before = _customer(uow, "+33612345678")
    assert before.email is None and before.country == "SN"  # the delivery address already told the country
    details = {
        "name": "Claire Dupont",
        "email": "Claire@Example.com",
        "phone": "+33612345678",
        "address": {"country": "fr", "city": "Lyon"},
    }
    handle = HandleStripeEvent(uow, od.ConfirmPayment(uow, CLOCK))
    assert handle(webhook("checkout.session.completed", payment, customer_details=details)) == "confirmed"
    after = _customer(uow, "+33612345678")
    assert after.id == before.id  # the same customer: nothing duplicated
    assert (after.name, after.email, after.country, after.city) == (
        "Claire",
        "claire@example.com",
        "SN",  # the delivery address came first: the card's billing address does not overwrite it
        "Dakar",
    )
    with uow(SHOP) as u:
        assert len(u.customers.search(q=None, after=None, limit=50)) == 1


def test_an_email_held_by_another_customer_is_not_taken_twice(uow):
    _, payment = pay(uow, FakeStripe())
    handle = HandleStripeEvent(uow, od.ConfirmPayment(uow, CLOCK))
    handle(webhook("checkout.session.completed", payment, customer_details={"email": "claire@example.com"}))
    gw = gateway(FakeStripe())
    other = od.PlaceOrder(uow, gw, CLOCK)(
        SHOP, variant_id=VARIANT, quantity=1, phone="+33698765432", name="Paul",
        channel=Channel.FACEBOOK, social_handle="paul", campaign_id=None, delivery=ADDRESS,
        email="buyer@example.eu",
    )  # fmt: skip
    pj.OnReservation(uow)(
        event(
            "inventory.reservation.held.v1",
            {"reference": str(other.id), "expires_at": (NOW + timedelta(minutes=20)).isoformat()},
        )
    )
    second = od.StartPayment(uow, gw, CLOCK)(other.token, PaymentMethod.CARD)
    done = webhook(
        "checkout.session.completed", second,
        customer_details={"email": "CLAIRE@example.com", "address": {"country": "FR", "city": "Paris"}},
        amount_total=second.amount.amount_minor, id="cs_test_123",
    )  # fmt: skip
    handle(done)
    paul = _customer(uow, "+33698765432")
    assert paul.email is None  # Claire already has it: one customer per email
    assert (paul.country, paul.city) == ("SN", "Dakar")  # delivery first; the email stays with Claire
