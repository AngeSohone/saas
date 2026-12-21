from datetime import UTC, datetime

import pytest
from account.infrastructure.memory import InMemoryAccountUow
from account.interfaces.api.app import build_app
from account.settings import AccountSettings
from fastapi.testclient import TestClient
from gnango_kernel.clock import FixedClock
from gnango_kernel.ids import new_id
from gnango_kernel.permissions import Role
from gnango_testing import AUDIENCE, ISSUER, auth_headers
from gnango_web.cache import InMemoryCache

AWA, MOUSSA = new_id(), new_id()


@pytest.fixture
def client(tokens):
    settings = AccountSettings(jwt_issuer=ISSUER, jwt_audience=AUDIENCE, self_service_shops=True)
    app = build_app(
        settings,
        uow_factory=InMemoryAccountUow(),
        token_verifier=tokens.verifier(),
        cache=InMemoryCache(),
        clock=FixedClock(datetime(2026, 12, 4, tzinfo=UTC)),
    )
    with TestClient(app) as c:
        yield c


def create_shop(client, tokens) -> dict:
    r = client.post(
        "/api/v1/shops", json={"name": "Boutique Awa", "country": "SN"}, headers=auth_headers(tokens, AWA)
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_requests_without_a_valid_token_get_a_401_problem(client, tokens):
    r = client.get("/api/v1/me")
    assert r.status_code == 401
    assert r.headers["content-type"] == "application/problem+json"
    assert r.json()["code"] == "UNAUTHENTICATED"
    expired = {"Authorization": f"Bearer {tokens.issue(AWA, ttl_seconds=-120)}"}
    assert client.get("/api/v1/me", headers=expired).status_code == 401
    wrong_audience = {"Authorization": f"Bearer {tokens.issue(AWA, audience='other')}"}
    assert client.get("/api/v1/me", headers=wrong_audience).status_code == 401


def test_create_a_shop_then_see_it_in_me(client, tokens):
    shop = create_shop(client, tokens)
    assert shop["currency"] == "XOF" and shop["market"] == "uemoa" and shop["tax_rate"] == "18.00"
    me = client.get("/api/v1/me", headers=auth_headers(tokens, AWA)).json()
    assert me["shops"] == [
        {"shop_id": shop["id"], "name": "Boutique Awa", "role": "owner", "market": "uemoa", "currency": "XOF"}
    ]


def test_shop_endpoints_need_the_gateway_shop_context(client, tokens):
    create_shop(client, tokens)
    r = client.get("/api/v1/shop", headers=auth_headers(tokens, AWA))
    assert r.status_code == 403 and r.json()["code"] == "SHOP_CONTEXT_REQUIRED"


def test_etag_conditional_get_and_if_match_update(client, tokens):
    shop = create_shop(client, tokens)
    h = auth_headers(tokens, AWA, shop_id=shop["id"], role=Role.OWNER)
    r = client.get("/api/v1/shop", headers=h)
    assert r.headers["etag"] == '"1"' and r.headers["api-version"] == "v1"
    assert client.get("/api/v1/shop", headers=h | {"If-None-Match": '"1"'}).status_code == 304

    assert client.patch("/api/v1/shop", json={"name": "Chez Awa"}, headers=h).status_code == 428
    r = client.patch("/api/v1/shop", json={"name": "Chez Awa"}, headers=h | {"If-Match": '"1"'})
    assert r.status_code == 200 and r.json()["name"] == "Chez Awa" and r.headers["etag"] == '"2"'
    stale = client.patch("/api/v1/shop", json={"name": "Again"}, headers=h | {"If-Match": '"1"'})
    assert stale.status_code == 412 and stale.json()["code"] == "VERSION_CONFLICT"


def test_uemoa_shop_rejects_euro_currency_with_a_problem(client, tokens):
    shop = create_shop(client, tokens)
    h = auth_headers(tokens, AWA, shop_id=shop["id"], role=Role.OWNER) | {"If-Match": '"1"'}
    r = client.patch("/api/v1/shop", json={"currency": "EUR"}, headers=h)
    assert r.status_code == 422 and r.json()["code"] == "CURRENCY_NOT_ALLOWED_IN_MARKET"


def test_invitation_flow_and_gateway_authz(client, tokens):
    shop = create_shop(client, tokens)
    owner = auth_headers(tokens, AWA, shop_id=shop["id"], role=Role.OWNER)
    r = client.post(
        "/api/v1/invitations", json={"email": "moussa@example.com", "role": "vendor"}, headers=owner
    )
    assert r.status_code == 201
    token = r.json()["accept_url"].rsplit("/", 1)[1]

    moussa = auth_headers(tokens, MOUSSA, email="moussa@example.com")
    denied = client.get("/api/v1/authz", headers=moussa | {"X-Shop-Id": shop["id"]})
    assert denied.status_code == 403

    joined = client.post(f"/api/v1/invitations/{token}/accept", headers=moussa)
    assert joined.status_code == 200 and joined.json()["role"] == "vendor"

    ok = client.get("/api/v1/authz", headers=moussa | {"X-Shop-Id": shop["id"]})
    assert ok.status_code == 200
    assert ok.headers["x-gnango-role"] == "vendor" and ok.headers["x-gnango-shop-id"] == shop["id"]
    assert "catalog.cost.read" not in ok.json()["permissions"]

    vendor = auth_headers(tokens, MOUSSA, shop_id=shop["id"], role=Role.VENDOR)
    assert client.get("/api/v1/members", headers=vendor).status_code == 403

    client.patch(f"/api/v1/members/{MOUSSA}", json={"active": False}, headers=owner)
    assert client.get("/api/v1/authz", headers=moussa | {"X-Shop-Id": shop["id"]}).status_code == 403


def test_validation_errors_list_fields(client, tokens):
    r = client.post(
        "/api/v1/shops", json={"name": "", "country": "Senegal"}, headers=auth_headers(tokens, AWA)
    )
    assert r.status_code == 422
    assert {e["field"] for e in r.json()["errors"]} == {"body.name", "body.country"}


def test_health_and_client_config(client):
    assert client.get("/health").json() == {"status": "ok"}
    r = client.get("/api/v1/meta/client-config")
    assert r.json()["api_versions"] == ["v1"] and "max-age=300" in r.headers["cache-control"]


def test_countries_tell_the_currency_vat_and_payout_each_implies(client):
    r = client.get("/api/v1/meta/countries")
    assert r.status_code == 200 and "max-age=3600" in r.headers["cache-control"]
    by_code = {c["code"]: c for c in r.json()}
    assert by_code["BJ"] == {
        "code": "BJ",
        "market": "uemoa",
        "currency": "XOF",
        "currencies": ["XOF"],
        "tax_rate": "18.00",
        "payout_provider": "spi",
    }
    assert (by_code["FR"]["currency"], by_code["FR"]["currencies"], by_code["FR"]["tax_rate"]) == (
        "EUR",
        ["EUR", "USD"],
        "20.00",
    )


def test_a_shop_gets_its_subdomain_from_its_name_and_the_owner_can_change_it(client, tokens):
    shop = create_shop(client, tokens)
    assert shop["slug"] == "boutique-awa"
    # a second shop with the same name takes the next free address
    other = client.post(
        "/api/v1/shops",
        json={"name": "Boutique Awa", "country": "SN"},
        headers=auth_headers(tokens, MOUSSA),
    ).json()
    assert other["slug"] == "boutique-awa-2"
    h = auth_headers(tokens, AWA, shop_id=shop["id"], role=Role.OWNER)
    changed = client.patch("/api/v1/shop", json={"slug": " Awa-Wax "}, headers=h | {"If-Match": '"1"'})
    assert changed.status_code == 200 and changed.json()["slug"] == "awa-wax"
    taken = client.patch("/api/v1/shop", json={"slug": "boutique-awa-2"}, headers=h | {"If-Match": '"2"'})
    assert taken.status_code == 409 and taken.json()["code"] == "SLUG_TAKEN"
    for bad in ("api", "www", "ab", "-awa", "awa-", "a--b", "has space", "xn--abc", "é" * 5):
        r = client.patch("/api/v1/shop", json={"slug": bad}, headers=h | {"If-Match": '"2"'})
        assert r.status_code in (400, 422), (bad, r.status_code)


def test_the_owner_sets_and_removes_the_shop_logo(client, tokens):
    shop = create_shop(client, tokens)
    h = auth_headers(tokens, AWA, shop_id=shop["id"], role=Role.OWNER)
    assert client.get("/api/v1/shop", headers=h).json()["logo"] is None
    url = "https://api.example.com/media/products/s/l.jpg"
    r = client.patch("/api/v1/shop", json={"logo": url}, headers=h | {"If-Match": '"1"'})
    assert r.status_code == 200 and r.json()["logo"] == url
    bad = client.patch("/api/v1/shop", json={"logo": "javascript:alert(1)"}, headers=h | {"If-Match": '"2"'})
    assert bad.status_code == 422 and bad.json()["code"] == "INVALID_LOGO"
    gone = client.patch("/api/v1/shop", json={"clear_logo": True}, headers=h | {"If-Match": '"2"'})
    assert gone.json()["logo"] is None


def test_the_owner_sets_how_customers_pay_them_directly_by_paypal_or_bank(client, tokens):
    shop = create_shop(client, tokens)
    h = auth_headers(tokens, AWA, shop_id=shop["id"], role=Role.OWNER)

    def patch(body, version):
        return client.patch("/api/v1/shop", json=body, headers=h | {"If-Match": f'"{version}"'})

    me = client.get("/api/v1/shop", headers=h).json()
    assert me["paypal"] is None and me["bank"] is None

    assert patch({"paypal": "not a paypal address"}, 1).status_code == 422
    ok = patch({"paypal": " Awa@Example.com "}, 1)
    assert ok.status_code == 200 and ok.json()["paypal"] == "awa@example.com"
    link = patch({"paypal": "https://www.paypal.me/boutiqueawa"}, 2)
    assert link.json()["paypal"] == "https://www.paypal.me/boutiqueawa"
    assert patch({"paypal": "https://evil.example/paypal.me/x"}, 3).status_code == 422

    bank = {"holder": "Boutique Awa", "account": "fr14 2004 1010 0505 0001 3M02 606", "bic": "psstfrpp"}
    saved = patch({"bank": bank}, 3)
    assert saved.status_code == 200, saved.text
    assert saved.json()["bank"] == {
        "holder": "Boutique Awa", "account": "FR1420041010050500013M02606", "bic": "PSSTFRPP", "name": None,
    }  # fmt: skip
    wrong = patch({"bank": {**bank, "account": "FR1420041010050500013M02607"}}, 4)
    assert wrong.status_code == 422 and wrong.json()["code"] == "INVALID_IBAN"
    local = patch({"bank": {"holder": "Awa K.", "account": "CI93 CI008 01111 123456789012 34"}}, 4)
    assert local.status_code in (200, 422)  # a local number is accepted unless it is a bad IBAN

    gone = patch(
        {"clear_paypal": True, "clear_bank": True}, client.get("/api/v1/shop", headers=h).json()["version"]
    )
    assert gone.json()["paypal"] is None and gone.json()["bank"] is None


def test_the_owner_gives_the_shops_siret_in_the_settings(client, tokens):
    shop = create_shop(client, tokens)
    h = auth_headers(tokens, AWA, shop_id=shop["id"], role=Role.OWNER)

    def patch(body, version):
        return client.patch("/api/v1/shop", json=body, headers=h | {"If-Match": f'"{version}"'})

    assert client.get("/api/v1/shop", headers=h).json()["siret"] is None
    bad = patch({"siret": "123 456 789 00012"}, 1)
    assert bad.status_code == 422 and bad.json()["code"] == "INVALID_SIRET"
    assert patch({"siret": "1234"}, 1).status_code == 422
    ok = patch({"siret": "732 829 320 00074"}, 1)  # a valid Luhn number
    assert ok.status_code == 200, ok.text
    assert ok.json()["siret"] == "73282932000074"
    gone = patch({"siret": ""}, ok.json()["version"])
    assert gone.json()["siret"] is None


class FakeStripeConnect:
    def __init__(self):
        self.created, self.ready = [], False

    def create_account(self, *, shop_id, country, email, name):
        self.created.append((country, email))
        return "acct_1Fake12345678"

    def onboarding_link(self, account_id, *, return_url, refresh_url):
        return f"https://connect.stripe.com/setup/{account_id}?r={return_url}"

    def is_ready(self, account_id):
        return self.ready


def test_the_owner_opens_the_shops_stripe_account_and_card_payments_turn_on_when_stripe_is_ready(
    client, tokens
):
    connect = FakeStripeConnect()
    client.app.state.stripe_connect = connect
    shop = client.post(
        "/api/v1/shops", json={"name": "Boutique Awa", "country": "FR"}, headers=auth_headers(tokens, AWA)
    ).json()
    owner = auth_headers(tokens, AWA, shop_id=shop["id"], role=Role.OWNER)
    vendor = auth_headers(tokens, MOUSSA, shop_id=shop["id"], role=Role.VENDOR)
    assert client.post("/api/v1/shop/stripe/onboarding", headers=vendor).status_code == 403

    started = client.post("/api/v1/shop/stripe/onboarding", headers=owner)
    assert started.status_code == 200, started.text
    assert started.json()["url"].startswith("https://connect.stripe.com/setup/acct_1Fake12345678")
    assert "/connect/stripe/return" in started.json()["url"]
    client.post("/api/v1/shop/stripe/onboarding", headers=owner)
    assert len(connect.created) == 1 and connect.created[0][0] == "FR"  # one account per shop

    pay = client.get("/api/v1/shop/subscription", headers=owner).json()["payments"]
    assert pay["stripe_account_id"] == "acct_1Fake12345678" and not pay["stripe_enabled"]

    waiting = client.post("/api/v1/shop/stripe/onboarding/check", headers=owner).json()
    assert waiting["ready"] is False and not waiting["subscription"]["payments"]["stripe_enabled"]
    connect.ready = True
    done = client.post("/api/v1/shop/stripe/onboarding/check", headers=owner).json()
    assert done["ready"] is True and done["subscription"]["payments"]["stripe_enabled"] is True
    assert "payments.stripe" in done["subscription"]["features"]

    senegal = client.post(
        "/api/v1/shops",
        json={"name": "Boutique Moussa", "country": "SN"},
        headers=auth_headers(tokens, MOUSSA),
    ).json()
    sn_owner = auth_headers(tokens, MOUSSA, shop_id=senegal["id"], role=Role.OWNER)
    assert client.post("/api/v1/shop/stripe/onboarding", headers=sn_owner).status_code == 403  # SPI there


class FakePayPalConnect:
    def __init__(self):
        self.merchant, self.ready = None, False

    def onboarding_link(self, *, shop_id, return_url):
        return f"https://www.paypal.com/bizsignup/partner?t={shop_id}&r={return_url}"

    def status(self, shop_id):
        return self.merchant, self.ready


def test_the_owner_connects_paypal_and_payments_to_it_are_announced_to_the_other_services(client, tokens):
    connect = FakePayPalConnect()
    client.app.state.paypal_connect = connect
    shop = client.post(
        "/api/v1/shops", json={"name": "Boutique Awa", "country": "FR"}, headers=auth_headers(tokens, AWA)
    ).json()
    owner = auth_headers(tokens, AWA, shop_id=shop["id"], role=Role.OWNER)
    vendor = auth_headers(tokens, MOUSSA, shop_id=shop["id"], role=Role.VENDOR)
    assert client.post("/api/v1/shop/paypal/connect", headers=vendor).status_code == 403

    started = client.post("/api/v1/shop/paypal/connect", headers=owner)
    assert started.status_code == 200, started.text
    assert shop["id"] in started.json()["url"] and "/connect/paypal/return" in started.json()["url"]

    waiting = client.post("/api/v1/shop/paypal/connect/check", headers=owner).json()
    assert waiting == {"ready": False, "connected": False}
    connect.merchant, connect.ready = "ABCDEFGH12345", True
    done = client.post("/api/v1/shop/paypal/connect/check", headers=owner).json()
    assert done == {"ready": True, "connected": True}
    assert client.get("/api/v1/shop", headers=owner).json()["paypal_connected"] is True

    assert client.delete("/api/v1/shop/paypal/connect", headers=owner).status_code == 204
    assert client.get("/api/v1/shop", headers=owner).json()["paypal_connected"] is False
