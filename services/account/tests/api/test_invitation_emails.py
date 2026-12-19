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


class FakeProvisioner:
    enabled = True

    def __init__(self, password: str | None = None, fail: bool = False) -> None:
        self.calls: list[str] = []
        self.password, self.fail = password, fail

    def provision(self, email: str):
        self.calls.append(email)
        if self.fail:
            raise RuntimeError("keycloak down")
        return self.password


def _client(tokens, mailer, provisioner):
    settings = AccountSettings(jwt_issuer=ISSUER, jwt_audience=AUDIENCE, self_service_shops=True)
    app = build_app(
        settings,
        uow_factory=InMemoryAccountUow(),
        token_verifier=tokens.verifier(),
        cache=InMemoryCache(),
        clock=FixedClock(datetime(2026, 12, 4, tzinfo=UTC)),
        mailer=mailer,
        provisioner=provisioner,
    )
    return TestClient(app)


def _open_shop(c, tokens):
    admin = {"Authorization": f"Bearer {tokens.issue(ADMIN, realm_roles=['admin'])}"}
    return c.post(
        "/api/v1/admin/shops",
        headers=admin,
        json={"name": "Boutique Awa", "country": "SN", "owner_email": "awa@example.com"},
    )


def test_a_new_owner_gets_an_account_and_a_temporary_password_in_the_email(tokens, mailer):
    prov = FakeProvisioner(password="Temp-Passw0rd-xyz")
    with _client(tokens, mailer, prov) as c:
        assert _open_shop(c, tokens).status_code == 201
    assert prov.calls == ["awa@example.com"]
    (mail,) = mailer.sent
    assert mail["temporary_password"] == "Temp-Passw0rd-xyz"


def test_an_owner_who_already_has_an_account_gets_no_password(tokens, mailer):
    with _client(tokens, mailer, FakeProvisioner()) as c:
        assert _open_shop(c, tokens).status_code == 201
    assert mailer.sent[0]["temporary_password"] is None


def test_a_keycloak_failure_does_not_block_the_invitation(tokens, mailer):
    with _client(tokens, mailer, FakeProvisioner(fail=True)) as c:
        assert _open_shop(c, tokens).status_code == 201
    assert mailer.sent[0]["temporary_password"] is None


def test_the_email_shows_the_password_only_when_there_is_one():
    _, text, page = render(
        "Awa", "owner", "https://x/y", "fr", 7, email="awa@example.com", temporary_password="Abc123def456ghi"
    )
    assert "Abc123def456ghi" in text and "Abc123def456ghi" in page and "awa@example.com" in text
    _, text, page = render("Awa", "owner", "https://x/y", "fr", 7, email="awa@example.com")
    assert "mot de passe temporaire" not in text and "temporaire" not in page


def test_generated_passwords_meet_the_realm_policy():
    from account.infrastructure.identity import temporary_password

    for _ in range(50):
        pw = temporary_password()
        assert (
            len(pw) >= 12
            and any(c.isdigit() for c in pw)
            and any(c.islower() for c in pw)
            and any(c.isupper() for c in pw)
        )
