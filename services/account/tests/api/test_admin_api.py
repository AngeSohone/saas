import pytest
from account.infrastructure.memory import InMemoryAccountUow
from account.interfaces.api.app import build_app
from account.settings import AccountSettings
from fastapi.testclient import TestClient
from gnango_kernel.ids import new_id
from gnango_testing import AUDIENCE, ISSUER
from gnango_web.cache import InMemoryCache

ADMIN, AWA = new_id(), new_id()


@pytest.fixture
def client(tokens):
    settings = AccountSettings(jwt_issuer=ISSUER, jwt_audience=AUDIENCE)
    app = build_app(
        settings, uow_factory=InMemoryAccountUow(), token_verifier=tokens.verifier(), cache=InMemoryCache()
    )
    with TestClient(app) as c:
        yield c


@pytest.fixture
def admin(tokens):
    return {"Authorization": f"Bearer {tokens.issue(ADMIN, realm_roles=['admin'])}"}


def test_shop_users_cannot_reach_the_admin_api(client, tokens):
    r = client.get("/api/v1/admin/integrations", headers={"Authorization": f"Bearer {tokens.issue(AWA)}"})
    assert r.status_code == 403 and r.json()["code"] == "PERMISSION_DENIED"
    assert client.get("/api/v1/admin/integrations").status_code == 401


def test_admin_configures_stripe_and_secrets_never_come_back(client, admin):
    listed = client.get("/api/v1/admin/integrations", headers=admin).json()
    assert {i["provider"] for i in listed} == {"stripe", "spi", "meta", "whatsapp", "tiktok_shop"}
    assert {i["kind"] for i in listed} == {"payment", "social"}

    r = client.patch(
        "/api/v1/admin/integrations/stripe",
        headers=admin,
        json={
            "settings": {"publishable_key": "pk_test_51AbcdefGHIJ"},
            "secrets": {"secret_key": "sk_test_51AbcdefGHIJ4242", "webhook_secret": "whsec_abcdefghijkl"},
            "enabled": True,
        },
    )
    assert r.status_code == 200, r.text
    assert r.headers["etag"] == '"1"' and r.headers["cache-control"] == "no-store"
    body = r.json()
    assert body["enabled"] and body["configured"] and body["environment"] == "sandbox"
    fields = {f["name"]: f for f in body["fields"]}
    assert fields["secret_key"] == {
        "name": "secret_key",
        "secret": True,
        "required": True,
        "pattern": fields["secret_key"]["pattern"],
        "value": None,
        "is_set": True,
        "hint": "sk_test_…4242",
    }
    assert "sk_test_51AbcdefGHIJ4242" not in r.text and "whsec_abcdefghijkl" not in r.text
    assert (
        "sk_test_51AbcdefGHIJ4242" not in client.get("/api/v1/admin/integrations/stripe", headers=admin).text
    )


def test_stale_if_match_and_invalid_values_are_problems(client, admin):
    ok = {"settings": {"app_id": "1234567890", "graph_api_version": "v24.0"}}
    assert client.patch("/api/v1/admin/integrations/meta", headers=admin, json=ok).status_code == 200
    stale = client.patch("/api/v1/admin/integrations/meta", headers=admin | {"If-Match": '"0"'}, json=ok)
    assert stale.status_code == 412
    bad = client.patch(
        "/api/v1/admin/integrations/meta", headers=admin, json={"secrets": {"app_secret": "not-hex"}}
    )
    assert bad.status_code == 422 and bad.json()["code"] == "INVALID_INTEGRATION_SETTING"
    incomplete = client.patch("/api/v1/admin/integrations/meta", headers=admin, json={"enabled": True})
    assert incomplete.status_code == 422 and incomplete.json()["code"] == "INTEGRATION_INCOMPLETE"
    assert client.get("/api/v1/admin/integrations/paypal", headers=admin).status_code == 404


def test_me_tells_the_client_who_is_admin(client, admin):
    assert client.get("/api/v1/me", headers=admin).json()["is_admin"] is True
