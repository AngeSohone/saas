from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from gnango_kernel.clock import FixedClock
from gnango_kernel.ids import new_id
from gnango_kernel.permissions import Role
from gnango_testing import AUDIENCE, ISSUER, auth_headers
from gnango_web.cache import InMemoryCache
from sales.application.emails import OnOrderEmail
from sales.application.projections import (
    OnCategoryChanged,
    OnProductChanged,
    OnReservation,
    OnShopChanged,
    OnStockChanged,
    OnSubscriptionChanged,
)
from sales.infrastructure.gateways import SandboxGateway
from sales.infrastructure.memory import InMemorySalesUow
from sales.interfaces.api.app import build_app
from sales.settings import SalesSettings

SHOP, AWA, MOUSSA = new_id(), new_id(), new_id()
PRODUCT, VARIANT = new_id(), new_id()
NOW = datetime(2026, 12, 6, 9, tzinfo=UTC)
LOCATION = new_id()


def ev(type_, data, subject=SHOP):
    return {"id": str(new_id()), "type": type_, "shopid": str(SHOP), "subject": str(subject), "data": data}


@pytest.fixture
def uow():
    uow = InMemorySalesUow()
    OnShopChanged(uow)(
        ev(
            "account.shop.created.v1",
            {"name": "Boutique Awa", "currency": "XOF", "country": "SN", "market": "uemoa"},
        )
    )
    OnSubscriptionChanged(uow)(  # payouts approved by an admin
        ev(
            "account.subscription.changed.v1",
            {"status": "active", "features": ["payments.spi"], "spi_merchant_id": "SN-MERCH-1"},
        )
    )
    OnProductChanged(uow)(
        ev(
            "catalog.product.created.v1",
            {"name": "Wax", "images": ["https://img/w.jpg"],
             "variants": [{"variant_id": str(VARIANT), "prices": [{"amount": 15000, "currency": "XOF"}]}]},
            PRODUCT,
        )
    )  # fmt: skip
    return uow


def stocked(uow, variant, available, version=1):
    OnStockChanged(uow)(
        ev(
            "inventory.stock.changed.v1",
            {"variant_id": str(variant), "location_id": str(LOCATION), "available": available},
            variant,
        )
        | {"aggregateversion": version}
    )


@pytest.fixture
def client(tokens, uow):
    app = build_app(
        SalesSettings(
            jwt_issuer=ISSUER,
            jwt_audience=AUDIENCE,
            payments_sandbox=True,
            spi_webhook_secret="spi-secret",
            stripe_webhook_secret="whsec_test",
            whatsapp_app_secret="wa-secret",
            whatsapp_verify_token="wa-verify",
        ),
        uow_factory=uow,
        token_verifier=tokens.verifier(),
        cache=InMemoryCache(),
        clock=FixedClock(NOW),
        gateway=SandboxGateway("https://app.gnango.test"),
    )
    with TestClient(app) as c:
        yield c


@pytest.fixture
def owner(tokens):
    return auth_headers(tokens, AWA, shop_id=SHOP, role=Role.OWNER)


@pytest.fixture
def vendor(tokens):
    return auth_headers(tokens, MOUSSA, shop_id=SHOP, role=Role.VENDOR)


def test_a_customer_buys_from_a_social_post_and_gets_a_receipt(client, uow, owner):
    page = client.get(f"/api/v1/public/shops/{SHOP}/products/{PRODUCT}")
    assert page.status_code == 200 and page.json()["methods"] == ["spi"]
    assert page.json()["variants"][0]["available"] is False  # no stock event yet: a hint only

    body = {"variant_id": str(VARIANT), "quantity": 2, "phone": "77 123 45 67", "name": "Fatou",
            "channel": "instagram", "social_handle": "@fatou.sn",
            "delivery": {"line": "Rue 10, Médina", "city": "Dakar", "country": "sn",
                         "landmark": "près du marché"}}  # fmt: skip
    url = f"/api/v1/public/shops/{SHOP}/orders"
    assert client.post(url, json=body).status_code == 428  # Idempotency-Key required
    no_address = {k: v for k, v in body.items() if k != "delivery"}
    assert client.post(url, json=no_address, headers={"Idempotency-Key": "na"}).status_code == 422
    short = body | {"delivery": {"line": "x", "city": "Dakar"}}
    assert client.post(url, json=short, headers={"Idempotency-Key": "sh"}).status_code == 422
    key = {"Idempotency-Key": "k1"}
    placed = client.post(url, json=body, headers=key)
    assert placed.status_code == 201, placed.text
    assert client.post(url, json=body, headers=key).json()["token"] == placed.json()["token"]  # replay
    order = placed.json()
    assert (order["status"], order["number"], order["total"]["amount"]) == ("placed", "C-000001", 30000)
    token = order["token"]

    order_id = client.get("/api/v1/orders", headers=owner).json()["items"][0]["id"]
    OnReservation(uow)(
        ev("inventory.reservation.held.v1",
           {"reference": order_id, "expires_at": (NOW + timedelta(minutes=20)).isoformat()})
    )  # fmt: skip
    held = client.get(f"/api/v1/public/orders/{token}").json()
    assert held["status"] == "awaiting_payment"
    assert 0 < held["seconds_left"] <= 20 * 60  # by the server's clock, whatever the phone says

    payment = client.post(f"/api/v1/public/orders/{token}/payments", json={"method": "spi"})
    assert payment.status_code == 201
    pay = payment.json()
    assert pay["checkout_url"] == f"https://app.gnango.test/pay/sandbox/{pay['id']}?t={token}"
    qr = client.get(f"/api/v1/public/payments/{pay['id']}/qr.svg?t={token}")  # to pay from another device
    assert qr.status_code == 200 and qr.headers["content-type"] == "image/svg+xml" and b"<svg" in qr.content
    assert client.get(f"/api/v1/public/payments/{pay['id']}/qr.svg?t={'x' * 20}").status_code == 404
    bad = client.post(f"/api/v1/public/payments/{pay['id']}/sandbox", json={"token": "x" * 20, "paid": True})
    assert bad.status_code == 404
    done = client.post(f"/api/v1/public/payments/{pay['id']}/sandbox", json={"token": token, "paid": True})
    assert done.json()["status"] == "confirmed"
    # a paid order has nothing left to scan
    assert client.get(f"/api/v1/public/payments/{pay['id']}/qr.svg?t={token}").status_code == 404

    status = client.get(f"/api/v1/public/orders/{token}").json()
    assert status["status"] == "paid" and status["receipt_token"]
    receipt = client.get(f"/api/v1/public/receipts/{status['receipt_token']}").json()
    assert receipt["sale"]["receipt_number"] == "2026-000001"
    assert receipt["sale"]["buyer"]["phone"] == "+221 •• •• 45 67"  # masked on public pages
    assert receipt["sale"]["buyer"]["social_handle"] is None
    pdf = client.get(f"/api/v1/public/receipts/{status['receipt_token']}/pdf")
    assert pdf.headers["content-type"] == "application/pdf" and pdf.content.startswith(b"%PDF")

    detail = client.get(f"/api/v1/orders/{order_id}", headers=owner).json()
    assert detail["buyer"] == {
        "customer_id": detail["buyer"]["customer_id"], "name": "Fatou", "phone": "+221771234567",
        "social_handle": "fatou.sn", "email": None,
    }  # fmt: skip
    assert detail["sale"]["receipt_number"] == "2026-000001" and detail["payments"][0]["method"] == "spi"
    assert detail["delivery"] == {
        "line": "Rue 10, Médina", "city": "Dakar", "country": "SN", "landmark": "près du marché",
    }  # fmt: skip
    assert status["delivery"]["city"] == "Dakar"  # the customer sees where it goes
    [fatou] = client.get("/api/v1/customers?q=771234567", headers=owner).json()["items"]
    assert (fatou["city"], fatou["country"]) == ("Dakar", "SN")  # the delivery city fills the book
    [customer] = client.get("/api/v1/customers?q=771234567", headers=owner).json()["items"]
    assert customer["socials"]["instagram"] == "fatou.sn" and customer["orders_count"] == 1
    assert (
        client.get("/api/v1/payments?status=confirmed", headers=owner).json()["items"][0]["id"] == pay["id"]
    )


def test_vendors_record_shop_sales_and_keep_the_customer_book(client, uow, vendor, owner):
    stocked(uow, VARIANT, 50)  # only what is in stock is sold
    created = client.post(
        "/api/v1/customers",
        json={"phone": "+221 77 000 11 22", "name": "Ibou", "socials": {"tiktok": "@ibou"}},
        headers=vendor,
    )
    assert created.status_code == 201, created.text
    customer = created.json()
    assert (
        client.post("/api/v1/customers", json={"phone": "770001122", "name": "X"}, headers=vendor).status_code
        == 409
    )
    renamed = client.patch(
        f"/api/v1/customers/{customer['id']}",
        json={"name": "Ibrahima", "socials": {"tiktok": "ibou", "facebook": "ibrahima.d"}, "notes": "fidèle"},
        headers=vendor | {"If-Match": '"1"'},
    )
    assert renamed.status_code == 200 and renamed.json()["version"] == 2

    sale = client.post(
        "/api/v1/sales",
        json={"lines": [{"variant_id": str(VARIANT), "quantity": 1}], "phone": "770001122",
              "name": "Ibrahima", "method": "cash"},
        headers=vendor | {"Idempotency-Key": "s1"},
    )  # fmt: skip
    assert sale.status_code == 201, sale.text
    assert (sale.json()["receipt_number"], sale.json()["channel"]) == ("2026-000001", "store")
    sales = client.get(f"/api/v1/sales?customer_id={customer['id']}", headers=owner).json()["items"]
    assert [s["id"] for s in sales] == [sale.json()["id"]]
    assert client.get(f"/api/v1/customers/{customer['id']}", headers=owner).json()["orders_count"] == 1
    refused = client.post(
        "/api/v1/sales",
        json={"lines": [{"variant_id": str(VARIANT), "quantity": 1}], "phone": "770001122", "name": "I",
              "method": "cash", "channel": "facebook"},
        headers=vendor | {"Idempotency-Key": "s2"},
    )  # fmt: skip
    assert refused.status_code == 422 and refused.json()["code"] == "SOCIAL_ACCOUNT_REQUIRED"


def test_a_uemoa_shop_with_approved_card_payouts_offers_the_card_too(client, uow):
    page = f"/api/v1/public/shops/{SHOP}/products/{PRODUCT}"
    assert client.get(page).json()["methods"] == ["spi"]  # card payouts not approved yet
    OnSubscriptionChanged(uow)(
        ev(
            "account.subscription.changed.v1",
            {
                "status": "active",
                "features": ["payments.spi", "payments.stripe"],
                "spi_merchant_id": "SN-MERCH-1",
                "stripe_account_id": "acct_1Awa",
            },
        )
    )
    assert client.get(page).json()["methods"] == ["spi", "card"]


class FakeMailer:
    def __init__(self):
        self.sent = []

    def send_received(self, *, order, shop, status_url):
        self.sent.append(("received", order.buyer.email, order.language, status_url))

    def send_review_invitation(self, *, order, shop, products, review_url):
        self.sent.append(("review", order.number, tuple(products), review_url))

    def send_shipped(self, *, order, shop, status_url):
        self.sent.append(("shipped", order.buyer.email, order.tracking_code, status_url))


def test_a_europe_customer_gives_an_email_and_is_told_when_the_order_is_received_and_shipped(
    client, uow, owner
):
    OnShopChanged(uow)(ev("account.shop.updated.v1", {"country": "FR", "market": "europe"}))
    OnSubscriptionChanged(uow)(
        ev(
            "account.subscription.changed.v1",
            {"status": "active", "features": ["payments.stripe"], "stripe_account_id": "acct_1Fr"},
        )
    )
    page = client.get(f"/api/v1/public/shops/{SHOP}/products/{PRODUCT}").json()
    assert page["collects_email"] is True
    url = f"/api/v1/public/shops/{SHOP}/orders"
    body = {"variant_id": str(VARIANT), "quantity": 1, "phone": "+33612345678", "name": "Camille",
            "channel": "web", "language": "en",
            "delivery": {"line": "12 rue des Lilas", "city": "Lyon"}}  # fmt: skip

    missing = client.post(url, json=body, headers={"Idempotency-Key": "e0"})
    assert missing.status_code == 422 and missing.json()["code"] == "EMAIL_REQUIRED"
    wrong = client.post(url, json={**body, "email": "not-an-email"}, headers={"Idempotency-Key": "e1"})
    assert wrong.status_code == 422 and wrong.json()["code"] == "INVALID_EMAIL"
    placed = client.post(
        url, json={**body, "email": " Camille@Example.COM "}, headers={"Idempotency-Key": "e2"}
    )
    assert placed.status_code == 201, placed.text
    token = placed.json()["token"]
    order_id = client.get("/api/v1/orders", headers=owner).json()["items"][0]["id"]
    detail = client.get(f"/api/v1/orders/{order_id}", headers=owner).json()
    assert detail["buyer"]["email"] == "camille@example.com"
    assert "email" not in client.get(f"/api/v1/public/orders/{token}").json()["buyer_name"]  # not public

    # not paid: nothing to ship
    ship = {
        "carrier": "Colissimo",
        "tracking_code": "6A12345678901",
        "tracking_url": "https://track.example/6A1",
    }
    assert client.put(f"/api/v1/orders/{order_id}/shipment", json=ship, headers=owner).status_code == 422

    held = (NOW + timedelta(minutes=20)).isoformat()
    OnReservation(uow)(ev("inventory.reservation.held.v1", {"reference": order_id, "expires_at": held}))
    pay = client.post(f"/api/v1/public/orders/{token}/payments", json={"method": "card"}).json()
    client.post(f"/api/v1/public/payments/{pay['id']}/sandbox", json={"token": token, "paid": True})
    paid = ev("sales.order.paid.v1", {}, order_id)
    mailer = FakeMailer()
    consumer = OnOrderEmail(uow, mailer, "https://app.example")
    consumer(paid)
    consumer(paid)  # delivered twice by the broker: one email
    assert mailer.sent == [("received", "camille@example.com", "en", f"https://app.example/o/{token}")]

    assert client.put(f"/api/v1/orders/{order_id}/shipment", json={**ship, "tracking_url": "http://x"},
                      headers=owner).status_code == 422  # https only  # fmt: skip
    shipped = client.put(f"/api/v1/orders/{order_id}/shipment", json=ship, headers=owner)
    assert shipped.status_code == 200, shipped.text
    out = shipped.json()
    assert out["carrier"] == "Colissimo" and out["tracking_code"] == "6A12345678901" and out["shipped_at"]
    public = client.get(f"/api/v1/public/orders/{token}").json()
    assert public["tracking_code"] == "6A12345678901" and public["carrier"] == "Colissimo"
    before = uow.event_types().count("sales.order.shipped.v1")
    again = client.put(f"/api/v1/orders/{order_id}/shipment", json=ship, headers=owner)
    assert again.status_code == 200 and uow.event_types().count("sales.order.shipped.v1") == before == 1

    consumer(ev("sales.order.shipped.v1", {}, order_id))
    assert mailer.sent[-1] == (
        "shipped",
        "camille@example.com",
        "6A12345678901",
        f"https://app.example/o/{token}",
    )


def test_a_shop_outside_europe_sends_no_order_email(client, uow, owner):
    mailer = FakeMailer()
    placed = client.post(
        f"/api/v1/public/shops/{SHOP}/orders",
        json={"variant_id": str(VARIANT), "quantity": 1, "phone": "+221771234567", "name": "Fatou",
              "channel": "web", "delivery": {"line": "Rue 10", "city": "Dakar"}, "email": "f@example.sn"},
        headers={"Idempotency-Key": "n1"},
    )  # fmt: skip
    assert placed.status_code == 201
    order_id = client.get("/api/v1/orders", headers=owner).json()["items"][0]["id"]
    OnOrderEmail(uow, mailer, "https://app.example")(ev("sales.order.paid.v1", {}, order_id))
    assert mailer.sent == []


def test_the_sandbox_is_closed_outside_dev(tokens, uow):
    app = build_app(
        SalesSettings(jwt_issuer=ISSUER, jwt_audience=AUDIENCE, payments_sandbox=False),
        uow_factory=uow,
        token_verifier=tokens.verifier(),
        cache=InMemoryCache(),
    )
    with TestClient(app) as c:
        page = c.get(f"/api/v1/public/shops/{SHOP}/products/{PRODUCT}").json()
        assert page["methods"] == []  # no provider configured: the page says online payment is unavailable
        r = c.post(f"/api/v1/public/payments/{new_id()}/sandbox", json={"token": "t" * 20, "paid": True})
        assert r.status_code == 404
    with pytest.raises(ValueError):
        SalesSettings(environment="prod", payments_sandbox=True)


def test_the_provider_webhooks_only_accept_signed_calls(client, uow):
    import hashlib
    import hmac
    import json

    spi_body = json.dumps({"id": "x", "reference": "y", "status": "paid"}).encode()
    good = hmac.new(b"spi-secret", spi_body, hashlib.sha256).hexdigest()
    assert client.post("/api/v1/public/webhooks/spi", content=spi_body).status_code == 400
    assert (
        client.post(
            "/api/v1/public/webhooks/spi", content=spi_body, headers={"x-spi-signature": "0" * 64}
        ).status_code
        == 400
    )
    ok = client.post("/api/v1/public/webhooks/spi", content=spi_body, headers={"x-spi-signature": good})
    assert ok.status_code == 200 and ok.json()["outcome"] == "ignored"  # signed, but about nothing we know

    assert client.post("/api/v1/public/webhooks/stripe", content=b"{}").status_code == 400
    assert (
        client.post(
            "/api/v1/public/webhooks/stripe", content=b"{}", headers={"stripe-signature": "t=1,v1=00"}
        ).status_code
        == 400
    )


def test_a_webhook_is_closed_when_its_provider_is_not_configured(tokens, uow):
    app = build_app(
        SalesSettings(jwt_issuer=ISSUER, jwt_audience=AUDIENCE, payments_sandbox=True),
        uow_factory=uow,
        token_verifier=tokens.verifier(),
        cache=InMemoryCache(),
        clock=FixedClock(NOW),
        gateway=SandboxGateway("https://app.gnango.test"),
    )
    with TestClient(app) as c:
        assert c.post("/api/v1/public/webhooks/spi", content=b"{}").status_code == 404
        assert c.post("/api/v1/public/webhooks/stripe", content=b"{}").status_code == 404


def test_the_share_link_carries_the_preview_tags_then_leads_to_the_payment_page(client):
    url = f"/api/v1/public/share/{SHOP}/{PRODUCT}?v={VARIANT}&ch=whatsapp"
    page = client.get(url)
    assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
    body = page.text
    assert '<meta property="og:title" content="Wax · 15 000 XOF">' in body
    assert '<meta property="og:image" content="https://img/w.jpg">' in body
    assert 'property="product:price:amount" content="15000"' in body
    target = f"http://localhost:5173/p/{SHOP}/{PRODUCT}?v={VARIANT}&amp;ch=whatsapp"
    assert f'<meta http-equiv="refresh" content="0;url={target}">' in body
    assert client.get(f"/api/v1/public/share/{SHOP}/{new_id()}").status_code == 404
    assert client.get(url.replace("whatsapp", 'evil"><script>')).status_code == 422  # no markup injection


def _held(uow, order_id):
    OnReservation(uow)(
        ev("inventory.reservation.held.v1",
           {"reference": order_id, "expires_at": (NOW + timedelta(minutes=20)).isoformat()})
    )  # fmt: skip


def test_a_vendor_rings_up_products_and_the_customer_pays_by_link_or_qr_code(client, uow, vendor, owner):
    body = {"lines": [{"variant_id": str(VARIANT), "quantity": 2}], "phone": "77 123 45 67", "name": "Fatou"}
    url = "/api/v1/sales/checkout"
    assert client.post(url, json=body, headers=vendor).status_code == 428  # Idempotency-Key required
    made = client.post(url, json=body, headers=vendor | {"Idempotency-Key": "c1"})
    assert made.status_code == 201, made.text
    again = client.post(url, json=body, headers=vendor | {"Idempotency-Key": "c1"})
    assert again.json()["id"] == made.json()["id"]  # replay: one order, one hold
    order = made.json()
    assert order["status"] == "placed" and order["created_by"] and order["token"]
    token = order["token"]
    _held(uow, order["id"])  # inventory holds the units

    qr = client.get(f"/api/v1/public/orders/{token}/qr.svg")  # the vendor shows it, the customer scans it
    assert qr.status_code == 200 and b"<svg" in qr.content
    pay = client.post(f"/api/v1/public/orders/{token}/payments", json={"method": "spi"}).json()
    client.post(f"/api/v1/public/payments/{pay['id']}/sandbox", json={"token": token, "paid": True})

    detail = client.get(f"/api/v1/orders/{order['id']}", headers=vendor).json()
    assert detail["status"] == "paid" and detail["sale"]["receipt_number"]
    assert "sales.order.paid.v1" in uow.event_types()  # inventory takes the units out
    assert client.get(f"/api/v1/public/orders/{token}/qr.svg").status_code == 404  # nothing left to pay


def test_a_failed_payment_releases_the_units_held_for_a_vendor_order(client, uow, vendor):
    body = {"lines": [{"variant_id": str(VARIANT), "quantity": 1}], "phone": "77 123 45 67", "name": "Fatou"}
    order = client.post(
        "/api/v1/sales/checkout", json=body, headers=vendor | {"Idempotency-Key": "c2"}
    ).json()
    token = order["token"]
    _held(uow, order["id"])
    pay = client.post(f"/api/v1/public/orders/{token}/payments", json={"method": "spi"}).json()
    failed = client.post(f"/api/v1/public/payments/{pay['id']}/sandbox", json={"token": token, "paid": False})
    assert failed.json()["status"] == "failed"
    detail = client.get(f"/api/v1/orders/{order['id']}", headers=vendor).json()
    assert detail["status"] == "cancelled" and detail["closed_reason"] == "payment_failed"
    assert "sales.order.cancelled.v1" in uow.event_types()  # inventory releases the hold
    assert client.get(f"/api/v1/public/orders/{token}/qr.svg").status_code == 404


def test_each_shop_has_its_own_customers_and_admins_see_them_all(client, uow, tokens, owner, vendor):
    from sales.domain.model import Customer

    other_shop = new_id()
    OnShopChanged(uow)(
        ev("account.shop.created.v1", {"name": "Chez Paul", "currency": "XOF", "country": "SN"}, other_shop)
        | {"shopid": str(other_shop)}
    )
    for shop, name in ((SHOP, "Fatou"), (other_shop, "Fatou D.")):
        with uow(shop) as u:
            u.customers.add(Customer.create(shop_id=shop, phone="+221771234567", name=name, now=NOW))
            u.commit()

    mine = client.get("/api/v1/customers", headers=owner).json()["items"]
    assert [c["name"] for c in mine] == ["Fatou"] and "person_id" not in mine[
        0
    ]  # one shop's book, no person key

    admin = {"Authorization": f"Bearer {tokens.issue(new_id(), realm_roles=['admin'])}"}
    for headers in (owner, vendor):
        assert client.get("/api/v1/admin/customers", headers=headers).status_code == 403
    everyone = client.get("/api/v1/admin/customers", headers=admin).json()["items"]
    assert {(c["shop_name"], c["name"]) for c in everyone} == {
        ("Boutique Awa", "Fatou"),
        ("Chez Paul", "Fatou D."),
    }
    assert len({c["person_id"] for c in everyone}) == 1  # the same person in both shops

    first = next(c for c in everyone if c["shop_name"] == "Boutique Awa")
    detail = client.get(f"/api/v1/admin/customers/{first['id']}", headers=admin).json()
    assert [(c["shop_name"], c["name"]) for c in detail["other_shops"]] == [("Chez Paul", "Fatou D.")]
    assert client.get(f"/api/v1/admin/customers/{first['id']}", headers=owner).status_code == 403


def _wa_post(client, body):
    import hashlib
    import hmac
    import json

    raw = json.dumps(body).encode()
    sig = "sha256=" + hmac.new(b"wa-secret", raw, hashlib.sha256).hexdigest()
    return client.post("/api/v1/public/webhooks/whatsapp", content=raw, headers={"x-hub-signature-256": sig})


def _wa_button(phone, answer, customer_id):
    message = {"from": phone.lstrip("+"), "type": "button", "button": {"payload": f"{answer}:{customer_id}"}}
    return {"entry": [{"changes": [{"value": {"messages": [message]}}]}]}


def _wa_text(phone, text):
    message = {"from": phone.lstrip("+"), "type": "text", "text": {"body": text}}
    return {"entry": [{"changes": [{"value": {"messages": [message]}}]}]}


def test_whatsapp_consent_is_asked_with_a_template_and_settled_by_the_customers_answer(client, owner, vendor):
    made = client.post(
        "/api/v1/customers", json={"phone": "77 123 45 67", "name": "Fatou"}, headers=owner
    ).json()
    assert made["whatsapp_consent"] == "unknown"
    cid, url = made["id"], "/api/v1/customers/{}/whatsapp-consent"

    asked = client.post(url.format(cid) + "/request", headers=vendor)
    assert asked.status_code == 200 and asked.json()["whatsapp_consent"] == "requested"
    [sent] = client.app.state.messenger.sent
    assert (
        sent["phone"] == "+221771234567" and sent["shop_name"] == "Boutique Awa" and sent["language"] == "fr"
    )

    # only the customer's own number can answer their request
    assert _wa_post(client, _wa_button("+221700000000", "OPTIN_YES", cid)).json()["applied"] == 0
    assert _wa_post(client, _wa_button("+221771234567", "OPTIN_YES", cid)).json()["applied"] == 1
    granted = client.get(f"/api/v1/customers/{cid}", headers=owner).json()
    assert granted["whatsapp_consent"] == "granted" and granted["whatsapp_consent_source"] == "reply"
    assert client.post(url.format(cid) + "/request", headers=owner).status_code == 422  # already answered

    # STOP, in plain text, at any time: everywhere that number is a customer
    assert _wa_post(client, _wa_text("+221771234567", "STOP")).json()["applied"] == 1
    assert client.get(f"/api/v1/customers/{cid}", headers=owner).json()["whatsapp_consent"] == "withdrawn"
    # a shop cannot bring back someone who stopped: only their own act can
    again = client.put(url.format(cid), json={"granted": True}, headers=owner)
    assert again.status_code == 422 and again.json()["code"] == "CONSENT_REFUSED"


def test_a_no_is_kept_and_an_unsolicited_yes_is_not_consent(client, owner):
    one = client.post(
        "/api/v1/customers", json={"phone": "77 123 45 67", "name": "Fatou"}, headers=owner
    ).json()
    # nobody asked: a "yes" button payload alone settles nothing
    assert _wa_post(client, _wa_button("+221771234567", "OPTIN_YES", one["id"])).json()["applied"] == 0
    client.post(f"/api/v1/customers/{one['id']}/whatsapp-consent/request", headers=owner)
    _wa_post(client, _wa_button("+221771234567", "OPTIN_NO", one["id"]))
    declined = client.get(f"/api/v1/customers/{one['id']}", headers=owner).json()
    assert declined["whatsapp_consent"] == "declined"
    assert (
        client.post(f"/api/v1/customers/{one['id']}/whatsapp-consent/request", headers=owner).status_code
        == 422
    )


def test_the_shop_records_consent_given_in_person_and_the_payment_page_checkbox_counts(client, uow, owner):
    one = client.post(
        "/api/v1/customers", json={"phone": "77 123 45 67", "name": "Fatou"}, headers=owner
    ).json()
    done = client.put(
        f"/api/v1/customers/{one['id']}/whatsapp-consent", json={"granted": True}, headers=owner
    )
    assert done.json()["whatsapp_consent"] == "granted" and done.json()["whatsapp_consent_source"] == "shop"

    body = {"variant_id": str(VARIANT), "quantity": 1, "phone": "78 765 43 21", "name": "Awa",
            "channel": "instagram", "social_handle": "@awa", "whatsapp_consent": True,
            "delivery": {"line": "Cité Keur Gorgui", "city": "Dakar"}}  # fmt: skip
    client.post(f"/api/v1/public/shops/{SHOP}/orders", json=body, headers={"Idempotency-Key": "w1"})
    [other] = client.get("/api/v1/customers?q=787654321", headers=owner).json()["items"]
    assert other["whatsapp_consent"] == "granted" and other["whatsapp_consent_source"] == "checkout"


def test_the_whatsapp_webhook_is_signed_and_the_handshake_needs_the_verify_token(client):
    url = "/api/v1/public/webhooks/whatsapp"
    assert client.post(url, content=b"{}").status_code == 400
    assert client.post(url, content=b"{}", headers={"x-hub-signature-256": "sha256=00"}).status_code == 400
    good = client.get(
        url, params={"hub.mode": "subscribe", "hub.verify_token": "wa-verify", "hub.challenge": "42"}
    )
    assert good.status_code == 200 and good.text == "42"
    bad = client.get(url, params={"hub.mode": "subscribe", "hub.verify_token": "nope", "hub.challenge": "42"})
    assert bad.status_code == 404


def test_the_delivery_fee_is_added_by_the_server_and_free_above_the_shops_threshold(
    client, uow, owner, vendor
):
    OnShopChanged(uow)(
        ev("account.shop.updated.v1", {"delivery_fee": 1500, "free_delivery_from": 40000})
    )  # set by the owner in the shop settings
    page = client.get(f"/api/v1/public/shops/{SHOP}/products/{PRODUCT}").json()
    assert page["delivery_fee"]["amount"] == 1500 and page["free_delivery_from"]["amount"] == 40000

    address = {"line": "Rue 10, Médina", "city": "Dakar"}
    body = {"variant_id": str(VARIANT), "quantity": 1, "phone": "77 123 45 67", "name": "Fatou",
            "channel": "instagram", "social_handle": "@fatou.sn", "delivery": address}  # fmt: skip
    url = f"/api/v1/public/shops/{SHOP}/orders"
    small = client.post(url, json=body, headers={"Idempotency-Key": "d1"}).json()
    assert small["total"]["amount"] == 15000 + 1500 and small["delivery_fee"]["amount"] == 1500

    big = client.post(url, json=body | {"quantity": 3}, headers={"Idempotency-Key": "d2"}).json()
    assert big["total"]["amount"] == 45000 and big["delivery_fee"] is None  # free from 40 000

    # the fee is paid with the order: the payment, the sale and the receipt carry it
    order_id = client.get("/api/v1/orders", headers=owner).json()["items"][-1]["id"]
    _held(uow, order_id)
    pay = client.post(f"/api/v1/public/orders/{small['token']}/payments", json={"method": "spi"}).json()
    assert pay["amount"]["amount"] == 16500
    client.post(f"/api/v1/public/payments/{pay['id']}/sandbox", json={"token": small["token"], "paid": True})
    detail = client.get(f"/api/v1/orders/{order_id}", headers=owner).json()
    assert detail["subtotal"]["amount"] == 15000 and detail["sale"]["delivery_fee"]["amount"] == 1500
    assert detail["sale"]["total"]["amount"] == 16500

    # a vendor's online sale is charged delivery only when it is delivered
    line = {"lines": [{"variant_id": str(VARIANT), "quantity": 1}], "phone": "78 765 43 21", "name": "Awa"}
    pick_up = client.post(
        "/api/v1/sales/checkout", json=line, headers=vendor | {"Idempotency-Key": "v1"}
    ).json()
    assert pick_up["delivery_fee"] is None and pick_up["total"]["amount"] == 15000
    delivered = client.post(
        "/api/v1/sales/checkout",
        json=line | {"delivery": address},
        headers=vendor | {"Idempotency-Key": "v2"},
    ).json()
    assert delivered["delivery_fee"]["amount"] == 1500 and delivered["total"]["amount"] == 16500


def test_express_delivery_has_its_own_fee_and_is_only_offered_when_the_shop_sets_one(client, uow, owner):
    address = {"line": "Rue 10, Médina", "city": "Dakar"}
    body = {"variant_id": str(VARIANT), "quantity": 1, "phone": "77 123 45 67", "name": "Fatou",
            "channel": "instagram", "social_handle": "@fatou.sn", "delivery": address,
            "delivery_option": "express"}  # fmt: skip
    url = f"/api/v1/public/shops/{SHOP}/orders"
    not_offered = client.post(url, json=body, headers={"Idempotency-Key": "e0"})
    assert not_offered.status_code == 422 and not_offered.json()["code"] == "EXPRESS_UNAVAILABLE"

    OnShopChanged(uow)(
        ev(
            "account.shop.updated.v1",
            {"delivery_fee": 1500, "free_delivery_from": 10000, "express_fee": 4000},
        )
    )
    page = client.get(f"/api/v1/public/shops/{SHOP}/products/{PRODUCT}").json()
    assert page["express_fee"]["amount"] == 4000
    express = client.post(url, json=body, headers={"Idempotency-Key": "e1"}).json()
    # free standard delivery above 10 000 does not make express free
    assert express["delivery_option"] == "express" and express["delivery_fee"]["amount"] == 4000
    assert express["total"]["amount"] == 15000 + 4000
    standard = client.post(
        url, json=body | {"delivery_option": "standard"}, headers={"Idempotency-Key": "e2"}
    ).json()
    assert (
        standard["delivery_fee"] is None and standard["total"]["amount"] == 15000
    )  # free above the threshold


def test_news_goes_only_to_customers_who_agreed_and_only_the_owner_sends_it(client, owner, vendor):
    def customer(phone, name):
        return client.post("/api/v1/customers", json={"phone": phone, "name": name}, headers=owner).json()[
            "id"
        ]

    yes, no_answer, stopped = (
        customer("77 111 11 11", "Aya"),
        customer("77 222 22 22", "Bo"),
        customer("77 333 33 33", "Cy"),
    )
    consent = "/api/v1/customers/{}/whatsapp-consent"
    client.put(consent.format(yes), json={"granted": True}, headers=owner)
    client.put(consent.format(stopped), json={"granted": True}, headers=owner)
    client.put(consent.format(stopped), json={"granted": False}, headers=owner)  # then stopped
    news = {"product_id": str(PRODUCT)}

    audience = client.get("/api/v1/whatsapp/news/audience", headers=owner).json()
    assert audience == {"audience": 1}  # not the one never asked, not the one who stopped
    assert client.get("/api/v1/whatsapp/news/audience", headers=vendor).status_code == 403
    assert (
        client.post(
            "/api/v1/whatsapp/news", json=news, headers=vendor | {"Idempotency-Key": "n0"}
        ).status_code
        == 403
    )

    sent = client.post("/api/v1/whatsapp/news", json=news, headers=owner | {"Idempotency-Key": "n1"})
    assert sent.status_code == 201 and sent.json() == {"audience": 1, "sent": 1, "failed": 0}
    [message] = [m for m in client.app.state.messenger.sent if m.get("kind") == "news"]
    assert (
        message["phone"] == "+221771111111"
        and message["product"]
        and f"/p/{SHOP}/{PRODUCT}" in message["link"]
    )
    assert no_answer not in str(message)

    # a retry (double click, flaky network) with the same key never sends twice
    again = client.post("/api/v1/whatsapp/news", json=news, headers=owner | {"Idempotency-Key": "n1"})
    assert again.json() == sent.json()
    assert len([m for m in client.app.state.messenger.sent if m.get("kind") == "news"]) == 1
    unknown = {"product_id": str(new_id())}
    assert (
        client.post(
            "/api/v1/whatsapp/news", json=unknown, headers=owner | {"Idempotency-Key": "n2"}
        ).status_code
        == 404
    )


def test_prices_include_vat_and_the_order_shows_the_vat_it_contains(client, uow):
    from decimal import Decimal

    from gnango_kernel.money import Money
    from sales.domain.model import Currency, vat_included

    # 15 000 with 18 % included is 2 288 of VAT (15 000 x 18 / 118, rounded); never added on top
    assert vat_included(Money(15000, Currency.XOF), Decimal("18")).amount_minor == 2288
    assert vat_included(Money(15000, Currency.XOF), Decimal(0)).amount_minor == 0

    address = {"line": "Rue 10, Médina", "city": "Dakar"}
    body = {"variant_id": str(VARIANT), "quantity": 1, "phone": "77 123 45 67", "name": "Fatou",
            "channel": "instagram", "social_handle": "@fatou.sn", "delivery": address}  # fmt: skip
    url = f"/api/v1/public/shops/{SHOP}/orders"
    OnShopChanged(uow)(
        ev("account.shop.updated.v1", {"delivery_fee": 1500, "express_fee": 4000, "tax_rate": "18.00"})
    )
    plain = client.post(url, json=body, headers={"Idempotency-Key": "v1"}).json()
    # VAT is inside the prices and the fee: the total is price + delivery, nothing added for VAT
    assert plain["total"]["amount"] == 15000 + 1500
    assert plain["tax"]["amount"] == 2288 + 229  # the 1 500 delivery fee carries 229
    express = client.post(
        url, json=body | {"delivery_option": "express"}, headers={"Idempotency-Key": "v2"}
    ).json()
    # the delivery fee carries VAT too (4 000 x 18 / 118 = 610)
    assert express["total"]["amount"] == 19000 and express["tax"]["amount"] == 2288 + 610

    OnShopChanged(uow)(ev("account.shop.updated.v1", {"tax_rate": "0.00"}))
    untaxed = client.post(url, json=body, headers={"Idempotency-Key": "v3"}).json()
    assert (
        untaxed["tax"] is None
        and untaxed["total"]["amount"] == 15000 + (untaxed["delivery_fee"] or {"amount": 0})["amount"]
    )


def test_a_product_has_a_shareable_payment_page_with_its_own_qr_code(client):
    qr = client.get(f"/api/v1/public/shops/{SHOP}/products/{PRODUCT}/qr.svg?v={VARIANT}")
    assert qr.status_code == 200 and qr.headers["content-type"].startswith("image/svg+xml")
    assert b"<svg" in qr.content
    # a product that is not on sale has no page to share
    assert client.get(f"/api/v1/public/shops/{SHOP}/products/{new_id()}/qr.svg").status_code == 404


def test_a_shop_has_a_shareable_catalogue_listing_its_products_on_sale(client, uow):
    page = client.get(f"/api/v1/public/shops/{SHOP}/catalog")
    assert page.status_code == 200
    body = page.json()
    assert body["shop"]["id"] == str(SHOP)
    wax = next(i for i in body["items"] if i["product_id"] == str(PRODUCT))
    assert wax["name"] == "Wax" and wax["price_from"]["amount"] == 15000

    assert body["categories"] == [] and wax["category_id"] is None  # no category known yet

    hair, braids = new_id(), new_id()
    OnCategoryChanged(uow)(ev("catalog.category.upserted.v1", {"name": "Cheveux"}, hair))
    OnCategoryChanged(uow)(
        ev("catalog.category.upserted.v1", {"name": "Mèches", "parent_id": str(hair)}, braids)
    )
    OnProductChanged(uow)(
        ev(
            "catalog.product.updated.v1",
            {"name": "Wax", "category_id": str(braids), "images": ["https://img/w.jpg"], "active": True,
             "variants": [{"variant_id": str(VARIANT), "prices": [{"amount": 15000, "currency": "XOF"}]}]},
            PRODUCT,
        )
    )  # fmt: skip
    body = client.get(f"/api/v1/public/shops/{SHOP}/catalog").json()
    wax = next(i for i in body["items"] if i["product_id"] == str(PRODUCT))
    assert wax["category_id"] == str(braids)
    assert [(c["name"], c["parent_id"]) for c in body["categories"]] == [
        ("Cheveux", None),
        ("Mèches", str(hair)),
    ]  # the parent comes with the category that holds the item

    qr = client.get(f"/api/v1/public/shops/{SHOP}/catalog/qr.svg")
    assert qr.status_code == 200 and b"<svg" in qr.content

    card = client.get(f"/api/v1/public/share/{SHOP}?ch=facebook")
    assert card.status_code == 200 and card.headers["content-type"].startswith("text/html")
    assert '<meta property="og:title"' in card.text and f"/c/{SHOP}?ch=facebook" in card.text

    unknown = new_id()
    assert client.get(f"/api/v1/public/shops/{unknown}/catalog").status_code == 404


def test_in_cote_d_ivoire_the_customer_may_pay_the_courier_by_spi_on_delivery(client, uow, owner):
    address = {"line": "Rue des Jardins, Cocody", "city": "Abidjan", "landmark": "près de la pharmacie"}
    body = {"variant_id": str(VARIANT), "quantity": 2, "phone": "07 07 16 24 44", "name": "Kouassi",
            "channel": "whatsapp", "delivery": address, "pay_on_delivery": True}  # fmt: skip
    url = f"/api/v1/public/shops/{SHOP}/orders"
    page = f"/api/v1/public/shops/{SHOP}/products/{PRODUCT}"

    # the fixture shop is in Senegal: not offered there
    assert client.get(page).json()["pay_on_delivery"] is False
    refused = client.post(url, json=body, headers={"Idempotency-Key": "d0"})
    assert refused.status_code == 422 and refused.json()["code"] == "PAY_ON_DELIVERY_UNAVAILABLE"

    OnShopChanged(uow)(
        ev("account.shop.updated.v1", {"country": "CI", "market": "uemoa", "delivery_fee": 1500})
    )
    assert client.get(page).json()["pay_on_delivery"] is True
    placed = client.post(url, json=body, headers={"Idempotency-Key": "d1"})
    assert placed.status_code == 201, placed.text
    order = placed.json()
    assert order["pay_on_delivery"] is True and order["total"]["amount"] == 2 * 15000 + 1500
    assert "courier_token" not in order  # the customer's page never carries the courier's key

    order_id = client.get("/api/v1/orders", headers=owner).json()["items"][0]["id"]
    detail = client.get(f"/api/v1/orders/{order_id}", headers=owner).json()
    # no link until the courier's phone and amount are set
    assert detail["courier_token"] is None and detail["courier_fee"] is None
    assert client.get(f"/api/v1/public/deliveries/{'y' * 24}").status_code == 404
    too_much = {"phone": "07 11 22 33 44", "fee": {"amount": 999999, "currency": "XOF"}}
    assert client.put(f"/api/v1/orders/{order_id}/courier", json=too_much, headers=owner).status_code == 422
    assigned = client.put(
        f"/api/v1/orders/{order_id}/courier",
        json={"phone": "07 11 22 33 44", "fee": {"amount": 1500, "currency": "XOF"}},
        headers=owner,
    )
    assert assigned.status_code == 200, assigned.text
    detail = assigned.json()
    assert detail["courier_phone"] == "+2250711223344" and detail["courier_fee"]["amount"] == 1500
    courier = detail["courier_token"]
    assert courier and courier != order["token"]
    # the courier's page does not show what the shop pays them, nor their phone
    assert "courier_fee" not in client.get(f"/api/v1/public/deliveries/{courier}").json()
    # not paid yet: nothing to hand over
    assert client.post(f"/api/v1/orders/{order_id}/courier/settled", headers=owner).status_code == 422
    # held for a day (not 20 minutes): the courier needs time to arrive
    held_until = (NOW + timedelta(hours=24)).isoformat()
    OnReservation(uow)(ev("inventory.reservation.held.v1", {"reference": order_id, "expires_at": held_until}))

    page_for_courier = client.get(f"/api/v1/public/deliveries/{courier}").json()
    assert (
        page_for_courier["customer_name"] == "Kouassi"
        and page_for_courier["customer_phone"] == "+2250707162444"
    )
    assert page_for_courier["delivery"]["line"] == "Rue des Jardins, Cocody"
    assert page_for_courier["total"]["amount"] == 31500 and page_for_courier["delivery_fee"]["amount"] == 1500
    assert page_for_courier["can_pay"] is True and page_for_courier["status"] == "awaiting_payment"
    qr = client.get(f"/api/v1/public/deliveries/{courier}/qr.svg")
    assert qr.status_code == 200 and b"<svg" in qr.content
    assert client.get(f"/api/v1/public/deliveries/{'x' * 20}").status_code == 404
    # the customer's own token is not a courier key
    assert client.get(f"/api/v1/public/deliveries/{order['token']}").status_code == 404

    # the customer pays by SPI on their phone (scanning the courier's QR code); the courier's page follows
    pay = client.post(f"/api/v1/public/orders/{order['token']}/payments", json={"method": "spi"}).json()
    client.post(f"/api/v1/public/payments/{pay['id']}/sandbox", json={"token": order["token"], "paid": True})
    done = client.get(f"/api/v1/public/deliveries/{courier}").json()
    assert done["status"] == "paid" and done["paid_at"] and done["can_pay"] is False
    assert (
        client.get(f"/api/v1/public/deliveries/{courier}/qr.svg").status_code == 404
    )  # nothing left to scan
    settled = client.post(f"/api/v1/orders/{order_id}/courier/settled", headers=owner)
    assert settled.status_code == 200 and settled.json()["courier_settled_at"]
    assert client.post(f"/api/v1/orders/{order_id}/courier/settled", headers=owner).status_code == 422
    assert (
        client.put(  # paid: the courier can no longer change
            f"/api/v1/orders/{order_id}/courier",
            json={"phone": "07 11 22 33 44", "fee": {"amount": 1000, "currency": "XOF"}},
            headers=owner,
        ).status_code
        == 422
    )
    assert "order.paid" in " ".join(uow.event_types()) or any(
        "paid" in t for t in uow.event_types()
    )  # stock leaves

    # without an address there is nowhere to deliver
    no_address = {k: v for k, v in body.items() if k != "delivery"}
    assert client.post(url, json=no_address, headers={"Idempotency-Key": "d2"}).status_code == 422


def test_a_cart_of_several_lines_makes_one_order_and_respects_the_unit_limit(client):
    url = f"/api/v1/public/shops/{SHOP}/orders"
    who = {
        "phone": "77 123 45 67",
        "name": "Fatou",
        "channel": "instagram",
        "social_handle": "@fatou.sn",
        "delivery": {"line": "Rue 10", "city": "Dakar"},
    }
    one = client.post(
        url,
        json=who
        | {
            "lines": [
                {"variant_id": str(VARIANT), "quantity": 1},
                {"variant_id": str(VARIANT), "quantity": 2},
            ]
        },
        headers={"Idempotency-Key": "cart1"},
    )
    assert one.status_code in (200, 201), one.text
    assert sum(x["quantity"] for x in one.json()["lines"]) == 3  # same article merged
    many = client.post(
        url,
        json=who | {"lines": [{"variant_id": str(VARIANT), "quantity": 21}]},
        headers={"Idempotency-Key": "cart2"},
    )
    assert many.status_code == 422
    assert client.get(f"/api/v1/public/shops/{SHOP}/catalog").json()["max_units"] == 20


def test_the_courier_takes_cash_and_marks_the_order_delivered_and_paid(client, uow, owner):
    OnShopChanged(uow)(
        ev("account.shop.updated.v1", {"country": "CI", "market": "uemoa", "delivery_fee": 1500})
    )
    address = {"line": "Rue des Jardins, Cocody", "city": "Abidjan"}
    body = {"variant_id": str(VARIANT), "quantity": 1, "phone": "07 07 16 24 44", "name": "Kouassi",
            "channel": "whatsapp", "delivery": address, "pay_on_delivery": True}  # fmt: skip
    placed = client.post(f"/api/v1/public/shops/{SHOP}/orders", json=body, headers={"Idempotency-Key": "c1"})
    assert placed.status_code == 201, placed.text
    order_id = client.get("/api/v1/orders", headers=owner).json()["items"][0]["id"]
    courier = client.put(
        f"/api/v1/orders/{order_id}/courier",
        json={"phone": "07 11 22 33 44", "fee": {"amount": 1500, "currency": "XOF"}},
        headers=owner,
    ).json()["courier_token"]
    held_until = (NOW + timedelta(hours=24)).isoformat()
    OnReservation(uow)(ev("inventory.reservation.held.v1", {"reference": order_id, "expires_at": held_until}))
    url = f"/api/v1/public/deliveries/{courier}/delivered"

    # nothing was paid: marking it delivered without the cash is refused
    assert client.post(url, json={"cash": False}).status_code == 422
    assert (
        client.post(f"/api/v1/public/deliveries/{'z' * 24}/delivered", json={"cash": True}).status_code == 404
    )

    done = client.post(url, json={"cash": True})
    assert done.status_code == 200, done.text
    page = done.json()
    assert page["status"] == "paid" and page["paid_at"] and page["delivered_at"] and page["can_pay"] is False
    assert page["payment_method"] == "cash"
    # a second tap changes nothing
    again = client.post(url, json={"cash": True}).json()
    assert again["delivered_at"] == page["delivered_at"]
    detail = client.get(f"/api/v1/orders/{order_id}", headers=owner).json()
    assert detail["status"] == "paid" and detail["delivered_at"]
    assert client.get("/api/v1/sales", headers=owner).json()["items"][0]["payment_method"] == "cash"


def test_a_shops_subdomain_opens_its_catalogue_and_is_the_link_that_is_shared(tokens, uow):
    OnShopChanged(uow)(ev("account.shop.updated.v1", {"name": "Boutique Awa", "slug": "boutique-awa"}))
    app = build_app(
        SalesSettings(
            jwt_issuer=ISSUER,
            jwt_audience=AUDIENCE,
            payments_sandbox=True,
            shop_url_template="https://{slug}.gnango.test",
            shop_domain="gnango.test",
        ),
        uow_factory=uow,
        token_verifier=tokens.verifier(),
        cache=InMemoryCache(),
        clock=FixedClock(NOW),
        gateway=SandboxGateway("https://app.gnango.test"),
    )
    with TestClient(app) as c:
        found = c.get("/api/v1/public/shops/by-slug/Boutique-Awa")  # case does not matter
        assert found.status_code == 200
        assert found.json() == {"shop_id": str(SHOP), "name": "Boutique Awa", "slug": "boutique-awa"}
        assert c.get("/api/v1/public/shops/by-slug/nobody").status_code == 404
        # the gateway's TLS gate: only <slug>.<SHOP_DOMAIN> of a real shop
        ask = "/api/v1/public/shop-domains/ask"
        assert c.get(ask, params={"domain": "boutique-awa.gnango.test"}).status_code == 200
        for refused in (
            "nobody.gnango.test",
            "boutique-awa.evil.test",
            "a.boutique-awa.gnango.test",
            "gnango.test",
        ):
            assert c.get(ask, params={"domain": refused}).status_code == 404, refused
        # the preview card sends visitors to the subdomain, not to <web>/c/<id>
        card = c.get(f"/api/v1/public/share/{SHOP}?ch=whatsapp")
        assert "https://boutique-awa.gnango.test?ch=whatsapp" in card.text.replace("&amp;", "&")
    # without the template the old link stays
    plain = TestClient(
        build_app(
            SalesSettings(jwt_issuer=ISSUER, jwt_audience=AUDIENCE, payments_sandbox=True),
            uow_factory=uow,
            token_verifier=tokens.verifier(),
            cache=InMemoryCache(),
            clock=FixedClock(NOW),
            gateway=SandboxGateway("https://app.gnango.test"),
        )
    )
    assert f"/c/{SHOP}" in plain.get(f"/api/v1/public/share/{SHOP}").text


def test_an_unpublished_product_is_not_in_the_catalogue_but_keeps_its_payment_page(client, uow):
    def announce(published):
        OnProductChanged(uow)(
            ev(
                "catalog.product.updated.v1",
                {"name": "Wax", "active": True, "published": published, "variants": [
                    {"variant_id": str(VARIANT), "prices": [{"amount": 15000, "currency": "XOF"}]}
                 ],
                },
                PRODUCT,
            )
        )  # fmt: skip

    def listed():
        items = client.get(f"/api/v1/public/shops/{SHOP}/catalog").json()["items"]
        return any(i["product_id"] == str(PRODUCT) for i in items)

    announce(False)
    assert not listed()
    assert (
        client.get(f"/api/v1/public/shops/{SHOP}/products/{PRODUCT}").status_code == 200
    )  # link still works
    announce(True)
    assert listed()


def test_a_customer_who_paid_reviews_the_product_and_is_invited_by_email(client, uow, owner):
    from sales.application.reviews import InviteReviewers

    OnShopChanged(uow)(ev("account.shop.updated.v1", {"country": "FR", "market": "europe"}))
    OnSubscriptionChanged(uow)(
        ev(
            "account.subscription.changed.v1",
            {"status": "active", "features": ["payments.stripe"], "stripe_account_id": "acct_1Fr"},
        )
    )
    body = {"variant_id": str(VARIANT), "quantity": 1, "phone": "+33612345678", "name": "Camille Durand",
            "channel": "web", "language": "fr", "email": "camille@example.com",
            "delivery": {"line": "12 rue des Lilas", "city": "Lyon"}}  # fmt: skip
    placed = client.post(
        f"/api/v1/public/shops/{SHOP}/orders", json=body, headers={"Idempotency-Key": "r1"}
    ).json()
    token = placed["token"]
    order_id = client.get("/api/v1/orders", headers=owner).json()["items"][0]["id"]
    reviews = f"/api/v1/public/orders/{token}/reviews"
    rate = f"{reviews}/{PRODUCT}"

    assert client.get(reviews).status_code == 404  # not paid: nothing to review
    held = (NOW + timedelta(minutes=20)).isoformat()
    OnReservation(uow)(ev("inventory.reservation.held.v1", {"reference": order_id, "expires_at": held}))
    pay = client.post(f"/api/v1/public/orders/{token}/payments", json={"method": "card"}).json()
    client.post(f"/api/v1/public/payments/{pay['id']}/sandbox", json={"token": token, "paid": True})

    form = client.get(reviews).json()
    assert [i["product_id"] for i in form["items"]] == [str(PRODUCT)] and form["items"][0]["review"] is None

    assert client.put(rate, json={"rating": 6}).status_code == 422
    assert client.put(f"{reviews}/{new_id()}", json={"rating": 5}).status_code == 404  # not in the order
    first = client.put(rate, json={"rating": 5, "comment": "  Très beau  "})
    assert first.status_code == 200, first.text
    assert first.json()["author"] == "Camille D." and first.json()["comment"] == "Très beau"
    client.put(rate, json={"rating": 4})  # they change their mind: still one review
    public = client.get(f"/api/v1/public/shops/{SHOP}/products/{PRODUCT}/reviews").json()
    assert public["count"] == 1 and public["average"] == 4.0 and public["reviews"][0]["rating"] == 4
    item = next(
        i for i in client.get(f"/api/v1/public/shops/{SHOP}/catalog").json()["items"]
        if i["product_id"] == str(PRODUCT)
    )  # fmt: skip
    assert item["rating"] == 4.0 and item["review_count"] == 1

    # the shop itself can be rated too, once per order
    assert client.get(reviews).json()["shop_review"] is None
    assert client.put(f"/api/v1/public/orders/{token}/shop-review", json={"rating": 0}).status_code == 422
    client.put(f"/api/v1/public/orders/{token}/shop-review", json={"rating": 3, "comment": "Livraison lente"})
    client.put(f"/api/v1/public/orders/{token}/shop-review", json={"rating": 5, "comment": "Super boutique"})
    assert client.get(reviews).json()["shop_review"]["rating"] == 5
    about_shop = client.get(f"/api/v1/public/shops/{SHOP}/reviews").json()
    assert about_shop["count"] == 1 and about_shop["average"] == 5.0
    assert about_shop["reviews"][0]["comment"] == "Super boutique"
    catalog = client.get(f"/api/v1/public/shops/{SHOP}/catalog").json()
    assert catalog["rating"] == 5.0 and catalog["review_count"] == 1
    shop_only = client.get(f"/api/v1/public/shops/{SHOP}/products/{PRODUCT}/reviews").json()
    assert shop_only["count"] == 1  # the product's own review is not the shop's

    mine = client.get("/api/v1/reviews", headers=owner).json()
    assert sorted(r["product_name"] for r in mine) == ["", "Wax"]  # "" is the review of the shop itself
    mine = [r for r in mine if r["product_name"] == "Wax"]
    hidden = client.patch(f"/api/v1/reviews/{mine[0]['id']}", json={"hidden": True}, headers=owner)
    assert hidden.status_code == 200 and hidden.json()["hidden"] is True
    gone = client.get(f"/api/v1/public/shops/{SHOP}/products/{PRODUCT}/reviews").json()
    assert gone["count"] == 0 and gone["reviews"] == []

    class Later:
        def now(self):
            return NOW + timedelta(days=30)

    mailer = FakeMailer()
    invite = InviteReviewers(uow, mailer, Later(), "https://app.example")
    assert invite() == 1 and invite() == 0  # once per order
    assert mailer.sent == [("review", placed["number"], ("Wax",), f"https://app.example/review/{token}")]


def test_the_variant_title_is_what_the_customer_reads(client, uow):
    OnProductChanged(uow)(
        ev(
            "catalog.product.updated.v1",
            {"name": "Wax", "active": True, "variants": [
                {"variant_id": str(VARIANT), "title": "Pack de 4", "attributes": {"taille": "M"},
                 "prices": [{"amount": 15000, "currency": "XOF"}]},
            ]},
            PRODUCT,
        )
    )  # fmt: skip
    page = client.get(f"/api/v1/public/shops/{SHOP}/products/{PRODUCT}").json()
    assert [v["label"] for v in page["variants"]] == ["Pack de 4"]


def test_the_customer_pays_by_paypal_or_bank_with_a_link_and_a_qr_code_and_the_owner_confirms(
    client, uow, owner
):
    page = f"/api/v1/public/shops/{SHOP}/products/{PRODUCT}"
    assert "paypal" not in client.get(page).json()["methods"]  # nothing given: not offered
    OnShopChanged(uow)(
        ev(
            "account.shop.updated.v1",
            {
                "manual_payments": {
                    "paypal": "https://paypal.me/boutiqueawa",
                    "bank": {
                        "holder": "Awa Diop",
                        "account": "FR7630006000011234567890189",
                        "bic": "AGRIFRPP",
                    },
                },
            },
        )
    )
    methods = client.get(page).json()["methods"]
    assert "paypal" in methods and "bank_transfer" in methods
    body = {"variant_id": str(VARIANT), "quantity": 1, "phone": "77 123 45 67", "name": "Fatou",
            "channel": "whatsapp", "delivery": {"line": "Rue 1", "city": "Dakar"}}  # fmt: skip
    placed = client.post(f"/api/v1/public/shops/{SHOP}/orders", json=body, headers={"Idempotency-Key": "m1"})
    assert placed.status_code == 201, placed.text
    token = placed.json()["token"]
    order_id = client.get("/api/v1/orders", headers=owner).json()["items"][0]["id"]
    _held(uow, order_id)

    paypal = client.post(f"/api/v1/public/orders/{token}/payments", json={"method": "paypal"})
    assert paypal.status_code == 201, paypal.text
    link = paypal.json()["checkout_url"]
    assert link == "https://paypal.me/boutiqueawa"  # XOF: PayPal cannot take it, no amount in the link
    qr = client.get(f"/api/v1/public/payments/{paypal.json()['id']}/qr.svg", params={"t": token})
    assert qr.status_code == 200 and b"<svg" in qr.content
    shown = client.get(f"/api/v1/public/orders/{token}").json()
    assert shown["manual_details"]["paypal"] == "https://paypal.me/boutiqueawa"
    assert shown["manual_details"]["reference"] == shown["number"]
    assert "sales.order.hold-extended.v1" in uow.event_types()  # the units wait for the transfer

    bank = client.post(f"/api/v1/public/orders/{token}/payments", json={"method": "bank_transfer"})
    assert bank.status_code == 201, bank.text
    detail = client.get(f"/api/v1/public/orders/{token}").json()["manual_details"]
    assert detail["account"] == "FR7630006000011234567890189" and detail["holder"] == "Awa Diop"
    qr = client.get(f"/api/v1/public/payments/{bank.json()['id']}/qr.svg", params={"t": token})
    assert qr.status_code == 200 and b"<svg" in qr.content  # the SEPA transfer QR

    done = client.post(f"/api/v1/orders/{order_id}/confirm-payment", headers=owner)
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "paid"
    assert "sales.order.paid.v1" in uow.event_types()
    again = client.post(f"/api/v1/orders/{order_id}/confirm-payment", headers=owner)
    assert again.status_code == 409 or again.status_code == 422


def test_a_sale_cuts_the_price_the_customer_sees_and_pays_only_while_it_runs(client, uow):
    page = f"/api/v1/public/shops/{SHOP}/products/{PRODUCT}"
    assert client.get(page).json()["sale"] is None
    versions = {"n": 1}

    def put_sale(starts, ends):
        sale = {"percent": 20, "label": "Black Friday", "starts_at": starts, "ends_at": ends}
        envelope = ev(
            "catalog.product.updated.v1",
            {"name": "Wax", "images": ["https://img/w.jpg"], "discount": sale,
             "variants": [{"variant_id": str(VARIANT), "prices": [{"amount": 15000, "currency": "XOF"}]}]},
            PRODUCT,
        )  # fmt: skip
        versions["n"] += 1
        OnProductChanged(uow)(envelope | {"aggregateversion": versions["n"]})

    put_sale("2026-12-01T00:00:00+00:00", "2026-12-31T00:00:00+00:00")  # NOW is 6 December: running
    shown = client.get(page).json()
    assert shown["sale"]["percent"] == 20 and shown["sale"]["label"] == "Black Friday"
    [v] = shown["variants"]
    assert v["price"]["amount"] == 12000 and v["compare_at"]["amount"] == 15000
    catalogue = client.get(f"/api/v1/public/shops/{SHOP}/catalog").json()["items"][0]
    assert catalogue["price_from"]["amount"] == 12000 and catalogue["sale"]["percent"] == 20

    body = {"variant_id": str(VARIANT), "quantity": 2, "phone": "77 123 45 67", "name": "Fatou",
            "channel": "whatsapp", "delivery": {"line": "Rue 1", "city": "Dakar"}}  # fmt: skip
    placed = client.post(f"/api/v1/public/shops/{SHOP}/orders", json=body, headers={"Idempotency-Key": "s1"})
    assert placed.status_code == 201, placed.text
    assert placed.json()["total"]["amount"] >= 24000  # 2 x 12000, delivery excluded or added
    assert placed.json()["lines"][0]["unit_price"]["amount"] == 12000

    put_sale("2027-01-06T00:00:00+00:00", "2027-02-03T00:00:00+00:00")  # not started yet
    after = client.get(page).json()
    assert after["sale"] is None and after["variants"][0]["price"]["amount"] == 15000
    assert after["variants"][0]["compare_at"] is None


def business(uow):
    """The Business plan: the analysis option is on."""
    OnSubscriptionChanged(uow)(
        ev(
            "account.subscription.changed.v1",
            {"status": "active", "features": ["payments.spi", "analytics"], "spi_merchant_id": "SN-MERCH-1"},
        )
    )


def test_the_analysis_is_part_of_the_business_plan(client, owner, vendor):
    for path in (
        "/api/v1/analytics",
        "/api/v1/analytics/monthly",
        "/api/v1/analytics/customers",
        "/api/v1/expenses",
    ):
        refused = client.get(path, headers=owner)
        assert refused.status_code == 403, path
        assert refused.json()["code"] == "PLAN_FEATURE_REQUIRED", path


def test_the_analysis_shows_revenue_best_sellers_and_the_products_that_do_not_sell(
    client, uow, owner, vendor
):
    business(uow)
    stocked(uow, VARIANT, 50)
    other = new_id()
    OnProductChanged(uow)(
        ev(
            "catalog.product.created.v1",
            {"name": "Bazin", "images": [],
             "variants": [{"variant_id": str(other), "prices": [{"amount": 9000, "currency": "XOF"}]}]},
            new_id(),
        )
    )  # fmt: skip
    empty = client.get("/api/v1/analytics", headers=owner).json()
    assert empty["revenue"]["amount"] == 0 and empty["orders"] == 0 and empty["top"] == []
    assert {f["name"] for f in empty["flop"]} == {"Wax", "Bazin"}  # on sale, nothing sold yet

    for n, qty in enumerate((2, 1), start=1):
        sold = client.post(
            "/api/v1/sales",
            json={"lines": [{"variant_id": str(VARIANT), "quantity": qty}], "phone": f"77000112{n}",
                  "name": "Ibrahima", "method": "cash"},
            headers=vendor | {"Idempotency-Key": f"an{n}"},
        )  # fmt: skip
        assert sold.status_code == 201, sold.text

    report = client.get("/api/v1/analytics", headers=owner).json()
    assert report["revenue"]["amount"] == 45000 and report["orders"] == 2
    assert report["average_basket"]["amount"] == 22500 and report["previous_revenue"]["amount"] == 0
    assert [(f["name"], f["units"], f["revenue"]["amount"]) for f in report["top"]] == [("Wax", 3, 45000)]
    assert report["flop"][0]["name"] == "Bazin" and report["flop"][0]["units"] == 0  # unsold comes first
    assert len(report["days"]) == 1 and report["days"][0]["orders"] == 2
    assert (
        client.get("/api/v1/analytics?start=2026-01-01&end=2026-01-31", headers=owner).json()["orders"] == 0
    )


def test_the_monthly_report_adds_charges_carts_and_customers_by_zone(client, uow, owner, vendor):
    business(uow)
    stocked(uow, VARIANT, 50)
    for n, (phone, name) in enumerate((("770001121", "Ibrahima"), ("770001122", "Fatou")), start=1):
        sold = client.post(
            "/api/v1/sales",
            json={"lines": [{"variant_id": str(VARIANT), "quantity": n}], "phone": phone, "name": name,
                  "method": "cash"},
            headers=vendor | {"Idempotency-Key": f"mo{n}"},
        )  # fmt: skip
        assert sold.status_code == 201, sold.text
    with uow(SHOP) as u:  # the payer's country and city come from their card or wallet
        for name, city in (("Ibrahima", "dakar"), ("Fatou", "Thiès")):
            customer = next(c for c in u.customers.search(q=name, after=None, limit=5))
            customer.country, customer.city = "SN", city
            u.customers.save(customer)
        u.commit()

    today = NOW.date().isoformat()
    # a vendor cannot see charges or profit
    assert client.get("/api/v1/analytics/monthly", headers=vendor).status_code == 403
    assert (
        client.post(
            "/api/v1/expenses",
            json={"spent_on": today, "category": "rent", "amount_minor": 1000},
            headers=vendor,
        ).status_code
        == 403
    )
    made = client.post(
        "/api/v1/expenses",
        json={"spent_on": today, "category": "rent", "label": "Loyer", "amount_minor": 10000},
        headers=owner,
    )
    assert made.status_code == 201, made.text
    assert client.get("/api/v1/expenses", headers=owner).json()[0]["label"] == "Loyer"

    report = client.get("/api/v1/analytics/monthly?months=3", headers=owner).json()["months"]
    assert len(report) == 3
    now = report[-1]
    assert now["revenue"]["amount"] == 45000 and now["orders"] == 2 and now["charges"]["amount"] == 10000
    assert now["net_revenue"]["amount"] <= now["revenue"]["amount"]
    assert report[0]["revenue"]["amount"] == 0 and report[0]["carts"] == 0

    zones = client.get("/api/v1/analytics/customers", headers=owner).json()
    assert [(z["country"], z["customers"], z["spent"]["amount"]) for z in zones["countries"]] == [
        ("SN", 2, 45000)
    ]
    assert [(z["city"], z["spent"]["amount"]) for z in zones["cities"]] == [
        ("Thiès", 30000),
        ("Dakar", 15000),
    ]
    assert (
        zones["top_customers"][0]["name"] == "Fatou" and zones["top_customers"][0]["spent"]["amount"] == 30000
    )

    assert client.delete(f"/api/v1/expenses/{made.json()['id']}", headers=owner).status_code == 204
    assert client.get("/api/v1/expenses", headers=owner).json() == []
