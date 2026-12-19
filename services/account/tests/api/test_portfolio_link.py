from datetime import UTC, datetime, timedelta

import pytest
from account.domain import portfolio_link as link
from account.infrastructure.memory import InMemoryAccountUow
from account.interfaces.api.app import build_app
from account.settings import AccountSettings
from fastapi.testclient import TestClient
from gnango_kernel.clock import FixedClock
from gnango_kernel.ids import new_id
from gnango_testing import AUDIENCE, ISSUER
from gnango_web.cache import InMemoryCache
from pydantic import ValidationError

SECRET = b"s" * 40
T0 = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
ADMIN, USER = new_id(), new_id()


def test_a_link_is_valid_for_24_hours_then_expired():
    issued = link.issue(SECRET, T0)
    assert issued.expires_at == T0 + timedelta(hours=24)
    assert link.check(SECRET, issued.token, T0 + timedelta(hours=23, minutes=59)) is link.LinkState.VALID
    assert link.check(SECRET, issued.token, T0 + timedelta(hours=24, seconds=1)) is link.LinkState.EXPIRED


def test_a_forged_or_altered_link_is_invalid_whatever_its_date():
    issued = link.issue(SECRET, T0)
    _, exp, nonce, sig = issued.token.split(".")
    later = f"v1.{int(exp) + 86400 * 30}.{nonce}.{sig}"  # extended expiry, same signature
    other_secret = link.issue(b"x" * 40, T0).token
    for bad in ("", "v1", "nope", later, other_secret, f"{issued.token}x", f"v2.{exp}.{nonce}.{sig}"):
        assert link.check(SECRET, bad, T0) is link.LinkState.INVALID


def build(tokens, now=T0):
    settings = AccountSettings(
        jwt_issuer=ISSUER,
        jwt_audience=AUDIENCE,
        portfolio_link_secret=SECRET.decode(),
        portfolio_calendly_url="",
    )
    app = build_app(
        settings,
        uow_factory=InMemoryAccountUow(),
        token_verifier=tokens.verifier(),
        cache=InMemoryCache(),
        clock=FixedClock(now),
    )
    return TestClient(app)


def test_only_a_platform_admin_creates_a_link_and_it_opens_the_portfolio(tokens):
    with build(tokens) as c:
        admin = {"Authorization": f"Bearer {tokens.issue(ADMIN, realm_roles=['admin'])}"}
        user = {"Authorization": f"Bearer {tokens.issue(USER)}"}
        assert c.post("/api/v1/admin/portfolio-links", headers=user).status_code == 403
        assert c.post("/api/v1/admin/portfolio-links").status_code == 401
        r = c.post("/api/v1/admin/portfolio-links", headers=admin)
        assert r.status_code == 201 and r.headers["cache-control"] == "no-store"
        body = r.json()
        assert body["url"].startswith("http://localhost:5173/portfolio?t=v1.")
        token = body["url"].split("?t=")[1]

        ok = c.get("/api/v1/meta/portfolio", params={"token": token})  # no sign-in needed
        assert ok.status_code == 200 and "noindex" in ok.headers["x-robots-tag"]
        content = ok.json()
        assert set(content["i18n"]) == {"fr", "en"} and content["data"]["email"] == "me@gnango.com"
        assert content["i18n"]["fr"]["availability"]


def test_without_a_valid_link_nothing_of_the_portfolio_is_sent(tokens):
    with build(tokens) as c:
        for token in ("", "garbage", "v1.9999999999.aa.bb"):
            r = c.get("/api/v1/meta/portfolio", params={"token": token})
            assert r.status_code == 404 and r.json()["code"] == "LINK_INVALID"
            assert "availability" not in r.text and "LexisNexis" not in r.text


def test_an_expired_link_answers_410(tokens):
    issued = link.issue(SECRET, T0 - timedelta(hours=30))
    with build(tokens) as c:
        r = c.get("/api/v1/meta/portfolio", params={"token": issued.token})
    assert r.status_code == 410 and r.json()["code"] == "LINK_EXPIRED" and "LexisNexis" not in r.text


def test_the_secret_is_required_outside_dev():
    with pytest.raises(ValidationError):
        AccountSettings(environment="prod", integrations_encryption_keys="x" * 44)
