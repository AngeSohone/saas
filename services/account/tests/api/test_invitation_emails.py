from datetime import UTC, datetime

import pytest
from account.infrastructure.mailer import render
from account.infrastructure.memory import InMemoryAccountUow
from account.interfaces.api.app import build_app
from account.settings import AccountSettings
from fastapi.testclient import TestClient
from gnango_kernel.clock import FixedClock
from gnango_kernel.ids import new_id
from gnango_kernel.permissions import Role
from gnango_testing import AUDIENCE, ISSUER, auth_headers
from gnango_web.cache import InMemoryCache
from pydantic import ValidationError

ADMIN, AWA = new_id(), new_id()


class FakeMailer:
    enabled = True

    def __init__(self) -> None:
        self.sent: list[dict] = []

    def send_invitation(self, **kw) -> None:
        self.sent.append(kw)


@pytest.fixture
def mailer():
    return FakeMailer()


@pytest.fixture
def client(tokens, mailer):
    settings = AccountSettings(jwt_issuer=ISSUER, jwt_audience=AUDIENCE, self_service_shops=True)
    app = build_app(
        settings,
        uow_factory=InMemoryAccountUow(),
        token_verifier=tokens.verifier(),
        cache=InMemoryCache(),
        clock=FixedClock(datetime(2026, 12, 4, tzinfo=UTC)),
        mailer=mailer,
    )
    with TestClient(app) as c:
        yield c


def test_the_owner_of_a_new_shop_gets_the_invitation_by_email(client, tokens, mailer):
    admin = {"Authorization": f"Bearer {tokens.issue(ADMIN, realm_roles=['admin'])}"}
    r = client.post(
        "/api/v1/admin/shops",
        headers=admin,
        json={"name": "Boutique Awa", "country": "SN", "owner_email": "awa@example.com"},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["emailed"] is True
    (mail,) = mailer.sent
    assert mail["to"] == "awa@example.com" and mail["shop_name"] == "Boutique Awa"
    assert mail["link"] == body["invitation_url"] and mail["role"] == "owner" and mail["language"] == "fr"


def test_a_member_invitation_is_emailed_too(client, tokens, mailer):
    shop = client.post(
        "/api/v1/shops", json={"name": "Boutique Awa", "country": "SN"}, headers=auth_headers(tokens, AWA)
    ).json()
    owner = auth_headers(tokens, AWA, shop_id=shop["id"], role=Role.OWNER)
    r = client.post(
        "/api/v1/invitations", json={"email": "moussa@example.com", "role": "vendor"}, headers=owner
    )
    assert r.status_code == 201 and r.json()["emailed"] is True
    (mail,) = mailer.sent
    assert mail["to"] == "moussa@example.com" and mail["link"] == r.json()["accept_url"]


def test_without_smtp_nothing_is_sent_and_the_link_is_still_returned(tokens):
    settings = AccountSettings(jwt_issuer=ISSUER, jwt_audience=AUDIENCE, self_service_shops=True)
    app = build_app(
        settings,
        uow_factory=InMemoryAccountUow(),
        token_verifier=tokens.verifier(),
        cache=InMemoryCache(),
    )
    with TestClient(app) as c:
        shop = c.post(
            "/api/v1/shops", json={"name": "Awa", "country": "SN"}, headers=auth_headers(tokens, AWA)
        ).json()
        owner = auth_headers(tokens, AWA, shop_id=shop["id"], role=Role.OWNER)
        r = c.post("/api/v1/invitations", json={"email": "m@example.com", "role": "vendor"}, headers=owner)
    assert r.json()["emailed"] is False and r.json()["accept_url"]


def test_the_email_is_in_the_shop_language_and_escapes_the_shop_name():
    subject, text, page = render("Chez <b>Awa</b>", "owner", "https://app.example/invitations/t", "en", 7)
    assert "join Chez <b>Awa</b> on Gnango" in subject and "as owner" in text
    assert "&lt;b&gt;" in page and "<b>Awa" not in page
    assert "propriétaire" in render("Awa", "owner", "https://x", "fr", 7)[1]


def test_clear_smtp_is_refused_outside_dev():
    with pytest.raises(ValidationError):
        AccountSettings(
            environment="prod",
            smtp_host="smtp.example.com",
            smtp_security="none",
            integrations_encryption_keys="x",
        )
