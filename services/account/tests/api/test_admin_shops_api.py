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

ADMIN, AWA, KOFI = new_id(), new_id(), new_id()
OWNER_EMAIL = "user-test@example.com"


@pytest.fixture
def client(tokens):
    settings = AccountSettings(jwt_issuer=ISSUER, jwt_audience=AUDIENCE)  # self-service shops off
    app = build_app(
        settings,
        uow_factory=InMemoryAccountUow(),
        token_verifier=tokens.verifier(),
        cache=InMemoryCache(),
        clock=FixedClock(datetime(2026, 12, 4, tzinfo=UTC)),
    )
    with TestClient(app) as c:
        yield c


@pytest.fixture
def admin(tokens):
    return {"Authorization": f"Bearer {tokens.issue(ADMIN, realm_roles=['admin'])}"}


def user(tokens, who, email):
    return {"Authorization": f"Bearer {tokens.issue(who, email=email)}"}


def open_shop(client, admin, country="SN", email="user-test@example.com", plan="starter"):
    r = client.post(
        "/api/v1/admin/shops",
        headers=admin,
        json={"name": "Boutique Awa", "country": country, "owner_email": email, "plan": plan},
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_owners_cannot_open_shops_themselves(client, tokens):
    r = client.post(
        "/api/v1/shops", json={"name": "X", "country": "SN"}, headers=user(tokens, AWA, OWNER_EMAIL)
    )
    assert r.status_code == 403
    assert client.get("/api/v1/admin/shops", headers=user(tokens, AWA, OWNER_EMAIL)).status_code == 403


def test_admin_opens_a_demo_shop_and_the_invited_owner_joins(client, tokens, admin):
    created = open_shop(client, admin)
    shop = created["shop"]
    assert shop["owners"] == [] and shop["pending_owner"] == "user-test@example.com"
    assert shop["subscription"]["plan"] == "starter" and shop["subscription"]["status"] == "trial"
    assert shop["subscription"]["ends_at"].startswith("2027-01-03")
    token = created["invitation_url"].rsplit("/", 1)[1]

    joined = client.post(f"/api/v1/invitations/{token}/accept", headers=user(tokens, AWA, OWNER_EMAIL))
    assert joined.status_code == 200 and joined.json()["role"] == "owner"
    listed = client.get("/api/v1/admin/shops", headers=admin).json()
    assert listed[0]["owners"] == ["user-test@example.com"] and listed[0]["pending_owner"] is None
    assert client.get("/api/v1/admin/shops?q=user-test@", headers=admin).json()[0]["id"] == shop["id"]
    assert client.get("/api/v1/admin/shops?q=nobody", headers=admin).json() == []


def test_the_country_sets_currency_and_vat_and_the_admin_may_pick_an_allowed_currency(client, admin):
    benin = open_shop(client, admin, country="BJ", email="b@x.bj")["shop"]
    assert (benin["market"], benin["currency"], benin["tax_rate"]) == ("uemoa", "XOF", "18.00")
    r = client.post(
        "/api/v1/admin/shops",
        headers=admin,
        json={"name": "Paris", "country": "FR", "currency": "USD", "owner_email": "p@x.fr"},
    )
    assert (r.json()["shop"]["currency"], r.json()["shop"]["tax_rate"]) == ("USD", "20.00")
    refused = client.post(
        "/api/v1/admin/shops",
        headers=admin,
        json={"name": "Dakar", "country": "SN", "currency": "EUR", "owner_email": "d@x.sn"},
    )
    assert refused.status_code == 422


def test_admin_changes_plan_features_and_payments_and_the_shop_sees_them(client, tokens, admin):
    shop = open_shop(client, admin)["shop"]
    shop_id = shop["id"]
    r = client.patch(
        f"/api/v1/admin/shops/{shop_id}/subscription",
        headers=admin | {"If-Match": '"1"'},
        json={
            "plan": "standard",
            "period_start": "2026-12-01T00:00:00Z",
            "period_end": "2027-12-01T00:00:00Z",
            "features": {"social.tiktok": True},
            "spi": {"enabled": True, "account_id": "MERCH-SN-0042"},
        },
    )
    assert r.status_code == 200, r.text
    sub = r.json()["subscription"]
    assert sub["status"] == "active" and sub["version"] == 2
    assert {"social.facebook", "social.whatsapp", "social.tiktok", "payments.spi"} <= set(sub["features"])
    assert sub["payments"]["spi_merchant_id"] == "MERCH-SN-0042"

    stale = client.patch(
        f"/api/v1/admin/shops/{shop_id}/subscription", headers=admin | {"If-Match": '"1"'}, json={}
    )
    assert stale.status_code == 412
    stripe = client.patch(
        f"/api/v1/admin/shops/{shop_id}/subscription",
        headers=admin,
        json={"stripe": {"enabled": True, "account_id": "acct_1AbCdEfGhIj"}},
    )
    assert stripe.status_code == 422 and stripe.json()["code"] == "SUBSCRIPTION_RULE_VIOLATED"

    # the owner joins and gets the features through /authz (what the gateway and the apps read)
    token = (
        client.post(
            "/api/v1/admin/shops",
            headers=admin,
            json={"name": "B", "country": "SN", "owner_email": "kofi@example.com", "plan": "starter"},
        )
        .json()["invitation_url"]
        .rsplit("/", 1)[1]
    )
    client.post(f"/api/v1/invitations/{token}/accept", headers=user(tokens, KOFI, "kofi@example.com"))
    kofi_shop = next(s for s in client.get("/api/v1/admin/shops", headers=admin).json() if s["name"] == "B")
    authz = client.get(
        "/api/v1/authz", headers=user(tokens, KOFI, "kofi@example.com") | {"X-Shop-Id": kofi_shop["id"]}
    ).json()
    assert authz["plan"] == "starter"
    assert set(authz["features"]) == {"social.share", "social.facebook", "social.whatsapp", "social.tiktok"}
    h = auth_headers(tokens, KOFI, shop_id=kofi_shop["id"], role=Role.OWNER)
    mine = client.get("/api/v1/shop/subscription", headers=h).json()
    assert mine["plan"] == "starter" and mine["max_users"] == 2


def test_plan_user_limit_blocks_extra_invitations(client, tokens, admin):
    token = open_shop(client, admin)["invitation_url"].rsplit("/", 1)[1]
    client.post(f"/api/v1/invitations/{token}/accept", headers=user(tokens, AWA, OWNER_EMAIL))
    shop_id = client.get("/api/v1/admin/shops", headers=admin).json()[0]["id"]
    h = auth_headers(tokens, AWA, shop_id=shop_id, role=Role.OWNER)
    # Starter allows 2 users: the owner + one invitation
    ok = client.post("/api/v1/invitations", headers=h, json={"email": "moussa@example.com", "role": "vendor"})
    assert ok.status_code == 201
    third = client.post(
        "/api/v1/invitations", headers=h, json={"email": "fatou@example.com", "role": "vendor"}
    )
    assert third.status_code == 422 and third.json()["code"] == "PLAN_LIMIT_REACHED"


def test_plans_catalogue(client, admin):
    plans = {p["plan"]: p for p in client.get("/api/v1/admin/plans", headers=admin).json()}
    assert plans["starter"]["trial_days"] == 30 and plans["starter"]["max_users"] == 2
    assert plans["business"]["max_users"] is None and "social.tiktok" in plans["business"]["features"]


def test_owner_enters_the_payout_account_then_confirms_it_from_the_emailed_link(client, tokens, admin):
    created = open_shop(client, admin, country="CI")
    token = created["invitation_url"].rsplit("/", 1)[1]
    client.post(f"/api/v1/invitations/{token}/accept", headers=user(tokens, AWA, OWNER_EMAIL))
    shop_id = created["shop"]["id"]
    owner = auth_headers(tokens, AWA, shop_id=shop_id, role=Role.OWNER)
    mine = client.get("/api/v1/shop/subscription", headers=owner).json()
    assert mine["payments"]["provider"] == "spi"

    body = {"account_id": "MERCH-CI-0042"}
    assert client.put("/api/v1/shop/payout-account", json=body, headers=owner).status_code == 428
    r = client.put(
        "/api/v1/shop/payout-account", json=body, headers=owner | {"If-Match": f'"{mine["version"]}"'}
    )
    assert r.status_code == 200, r.text
    pay = r.json()["payments"]
    # no SMTP in this test: nothing could be emailed, so the account is active at once
    assert pay["spi_enabled"] and not pay["spi_pending"] and pay["spi_merchant_id"] == "MERCH-CI-0042"
    assert client.post(f"/api/v1/meta/payout-confirmations/{shop_id}.nope").status_code in (404, 422)

    vendor = auth_headers(tokens, KOFI, shop_id=shop_id, role=Role.VENDOR)
    forbidden = client.put("/api/v1/shop/payout-account", json=body, headers=vendor | {"If-Match": '"2"'})
    assert forbidden.status_code == 403  # only owners decide where the money goes


def _owned_shop(client, tokens, admin, country="CI"):
    created = open_shop(client, admin, country=country)
    token = created["invitation_url"].rsplit("/", 1)[1]
    client.post(f"/api/v1/invitations/{token}/accept", headers=user(tokens, AWA, OWNER_EMAIL))
    shop_id = created["shop"]["id"]
    return shop_id, auth_headers(tokens, AWA, shop_id=shop_id, role=Role.OWNER)


def _gateway_asks(client, tokens, shop_id, uri, method="GET"):
    """What APISIX does before forwarding a request to a service."""
    headers = user(tokens, AWA, OWNER_EMAIL) | {
        "X-Shop-Id": shop_id,
        "X-Forwarded-Uri": uri,
        "X-Forwarded-Method": method,
    }
    return client.get("/api/v1/authz", headers=headers)


def test_suspended_shop_reaches_only_its_billing_until_an_admin_reinstates_it(client, tokens, admin):
    shop_id, _ = _owned_shop(client, tokens, admin)
    assert _gateway_asks(client, tokens, shop_id, "/api/v1/products").status_code == 200

    r = client.post(
        f"/api/v1/admin/shops/{shop_id}/suspension",
        headers=admin,
        json={"reason": "other", "note": "Contrôle"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["subscription"]["status"] == "suspended"
    assert r.json()["subscription"]["suspension"]["note"] == "Contrôle"

    refused = _gateway_asks(client, tokens, shop_id, "/api/v1/products?limit=10")
    assert refused.status_code == 403 and refused.json()["code"] == "SHOP_SUSPENDED"
    assert _gateway_asks(client, tokens, shop_id, "/api/v1/shop/billing").status_code == 200
    assert _gateway_asks(client, tokens, shop_id, "/api/v1/shop", "PATCH").status_code == 403
    own = client.get("/api/v1/authz", headers=user(tokens, AWA, OWNER_EMAIL) | {"X-Shop-Id": shop_id})
    assert own.status_code == 200 and own.json()["blocked"] is True  # the apps learn why

    assert client.delete(f"/api/v1/admin/shops/{shop_id}/suspension", headers=admin).status_code == 200
    assert _gateway_asks(client, tokens, shop_id, "/api/v1/products").status_code == 200


def test_owner_renews_online_and_the_shop_reopens(client, tokens, admin):
    shop_id, owner = _owned_shop(client, tokens, admin)
    client.post(f"/api/v1/admin/shops/{shop_id}/suspension", headers=admin, json={"reason": "non_payment"})

    billing = client.get("/api/v1/shop/billing", headers=owner).json()
    assert billing["method"] == "spi" and billing["online"] is True  # sandbox in dev
    assert {p["plan"]: p["monthly"]["amount"] for p in billing["prices"]}["standard"] == 15000

    started = client.post(
        "/api/v1/shop/billing/payments", headers=owner, json={"plan": "standard", "months": 12}
    )
    assert started.status_code == 201, started.text
    payment = started.json()
    assert payment["status"] == "pending" and payment["amount"] == {"amount": 180000, "currency": "XOF"}
    assert payment["checkout_url"].endswith(f"/billing/sandbox/{payment['id']}")

    done = client.post(f"/api/v1/shop/billing/sandbox/{payment['id']}", headers=owner, json={"paid": True})
    assert done.status_code == 200 and done.json()["status"] == "paid"
    again = client.post(f"/api/v1/shop/billing/sandbox/{payment['id']}", headers=owner, json={"paid": True})
    assert again.status_code == 200  # the provider may confirm twice: one extension only

    sub = client.get("/api/v1/shop/subscription", headers=owner).json()
    assert sub["status"] == "active" and sub["plan"] == "standard" and sub["ends_at"].startswith("2027-12-04")
    assert _gateway_asks(client, tokens, shop_id, "/api/v1/products").status_code == 200

    vendor = auth_headers(tokens, KOFI, shop_id=shop_id, role=Role.VENDOR)
    assert client.get("/api/v1/shop/billing", headers=vendor).status_code == 403


def test_admin_records_a_payment_received_and_the_shop_reopens(client, tokens, admin):
    shop_id, _ = _owned_shop(client, tokens, admin, country="FR")
    client.post(f"/api/v1/admin/shops/{shop_id}/suspension", headers=admin, json={"reason": "non_payment"})
    r = client.post(
        f"/api/v1/admin/shops/{shop_id}/payments",
        headers=admin,
        json={"plan": "business", "months": 1, "method": "bank_transfer", "reference": "VIR-2026-118"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["subscription"]["status"] == "active" and r.json()["subscription"]["plan"] == "business"
    history = client.get(f"/api/v1/admin/shops/{shop_id}/payments", headers=admin).json()
    assert (
        history[0]["amount"] == {"amount": 5490, "currency": "EUR"}
        and history[0]["reference"] == "VIR-2026-118"
    )
    owner_billing = auth_headers(tokens, AWA, shop_id=shop_id, role=Role.OWNER)
    assert client.get("/api/v1/shop/billing", headers=owner_billing).json()["method"] == "stripe"

    # the same payment feeds the tax summary of its shop's country: 54.90 EUR, VAT included at France's 20 %
    report = client.get("/api/v1/admin/earnings", headers=admin)
    assert report.status_code == 200, report.text
    [total] = report.json()["totals"]
    assert (total["country"], total["currency"], total["payments"]) == ("FR", "EUR", 1)
    assert (total["gross"], total["vat"], total["net"]) == (5490, 915, 4575)
    assert client.get("/api/v1/admin/earnings?country=SN", headers=admin).json()["totals"] == []
    csv = client.get("/api/v1/admin/earnings?format=csv", headers=admin)
    assert csv.headers["content-type"].startswith("text/csv") and "VIR-2026-118" in csv.text
    assert "54.9,9.15,45.75" in csv.text
    assert client.get("/api/v1/admin/earnings", headers=owner_billing).status_code == 403


def test_a_shop_opened_by_an_admin_gives_its_owner_every_feature_by_default(client, tokens, admin):
    created = client.post(
        "/api/v1/admin/shops",
        headers=admin,
        json={"name": "Boutique Awa", "country": "SN", "owner_email": "kofi@example.com"},
    ).json()
    assert created["shop"]["subscription"]["plan"] == "business"
    assert created["shop"]["subscription"]["status"] == "active"
    assert created["shop"]["subscription"]["ends_at"].startswith("2027-01-03")
    token = created["invitation_url"].rsplit("/", 1)[1]
    client.post(f"/api/v1/invitations/{token}/accept", headers=user(tokens, KOFI, "kofi@example.com"))
    shop_id = created["shop"]["id"]
    authz = client.get(
        "/api/v1/authz", headers=user(tokens, KOFI, "kofi@example.com") | {"X-Shop-Id": shop_id}
    ).json()
    assert authz["plan"] == "business" and authz["role"] == "owner"
    assert set(authz["features"]) >= {"social.share", "social.facebook", "social.whatsapp", "social.tiktok"}
    mine = client.get(
        "/api/v1/shop/subscription", headers=auth_headers(tokens, KOFI, shop_id=shop_id, role=Role.OWNER)
    ).json()
    assert mine["max_users"] is None


def test_an_admin_renames_a_shop_and_keeps_its_address(client, tokens, admin):
    shop = open_shop(client, admin)["shop"]
    r = client.patch(
        f"/api/v1/admin/shops/{shop['id']}", headers=admin, json={"name": "  Chez   Awa & Fils "}
    )
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Chez Awa & Fils" and r.json()["slug"] == shop["slug"]
    assert client.get(f"/api/v1/admin/shops/{shop['id']}", headers=admin).json()["name"] == "Chez Awa & Fils"
    assert (
        client.patch(f"/api/v1/admin/shops/{shop['id']}", headers=admin, json={"name": " "}).status_code
        == 422
    )


def test_only_platform_admins_rename_shops(client, tokens, admin):
    shop = open_shop(client, admin)["shop"]
    r = client.patch(
        f"/api/v1/admin/shops/{shop['id']}", headers=user(tokens, AWA, OWNER_EMAIL), json={"name": "X"}
    )
    assert r.status_code == 403
    assert client.get(f"/api/v1/admin/shops/{shop['id']}", headers=admin).json()["name"] == "Boutique Awa"


def test_the_admin_picks_what_the_shop_sells_and_the_owner_sees_it(client, tokens, admin):
    r = client.post(
        "/api/v1/admin/shops",
        headers=admin,
        json={
            "name": "Boutique Awa",
            "country": "SN",
            "owner_email": "kofi@example.com",
            "product_types": ["shoes", "clothing", "shoes"],
        },
    )
    assert r.status_code == 201, r.text
    created = r.json()
    assert created["shop"]["product_types"] == ["clothing", "shoes"]  # platform order, no duplicate
    token = created["invitation_url"].rsplit("/", 1)[1]
    client.post(f"/api/v1/invitations/{token}/accept", headers=user(tokens, KOFI, "kofi@example.com"))
    mine = client.get(
        "/api/v1/shop", headers=auth_headers(tokens, KOFI, shop_id=created["shop"]["id"], role=Role.OWNER)
    )
    assert mine.json()["product_types"] == ["clothing", "shoes"]


def test_an_unknown_product_type_is_refused(client, tokens, admin):
    r = client.post(
        "/api/v1/admin/shops",
        headers=admin,
        json={"name": "X", "country": "SN", "owner_email": "k@example.com", "product_types": ["spaceships"]},
    )
    assert r.status_code == 422 and r.json()["code"] == "INVALID_PRODUCT_TYPE"


def test_an_admin_changes_what_an_existing_shop_sells(client, tokens, admin):
    shop = open_shop(client, admin)["shop"]
    assert shop["product_types"] == []
    r = client.put(
        f"/api/v1/admin/shops/{shop['id']}/product-types",
        headers=admin,
        json={"product_types": ["food", "beauty"]},
    )
    assert r.status_code == 200, r.text
    assert r.json()["product_types"] == ["food", "beauty"]
    assert client.get(f"/api/v1/admin/shops/{shop['id']}", headers=admin).json()["product_types"] == [
        "food",
        "beauty",
    ]
    bad = client.put(
        f"/api/v1/admin/shops/{shop['id']}/product-types", headers=admin, json={"product_types": ["nope"]}
    )
    assert bad.status_code == 422 and bad.json()["code"] == "INVALID_PRODUCT_TYPE"


def test_only_platform_admins_change_product_types(client, tokens, admin):
    shop = open_shop(client, admin)["shop"]
    r = client.put(
        f"/api/v1/admin/shops/{shop['id']}/product-types",
        headers=user(tokens, AWA, OWNER_EMAIL),
        json={"product_types": ["food"]},
    )
    assert r.status_code == 403
