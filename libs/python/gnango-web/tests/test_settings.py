import pytest
from gnango_db.base import make_engine
from gnango_web.settings import ServiceSettings
from pydantic import ValidationError


def test_database_defaults_to_the_service_postgres_database(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    settings = ServiceSettings(service_name="catalog", _env_file=None)
    assert settings.database_url == "postgresql+psycopg://catalog:catalog@localhost:5432/catalog"


def test_only_postgresql_is_accepted():
    with pytest.raises(ValidationError):
        ServiceSettings(service_name="catalog", database_url="sqlite://", _env_file=None)
    with pytest.raises(ValueError, match="PostgreSQL"):
        make_engine("sqlite://")


def test_dev_tokens_are_refused_outside_dev():
    from gnango_testing.tokens import TokenFactory
    from gnango_web.app import build_token_verifier

    pem = TokenFactory().public_key_pem
    with pytest.raises(ValueError, match="ENVIRONMENT=dev"):
        build_token_verifier(
            ServiceSettings(service_name="x", environment="prod", jwt_public_key_pem=pem, _env_file=None)
        )


def test_dev_key_provider_routes_by_kid():
    import jwt as pyjwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    from gnango_web.auth import dev_key_provider

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    provider = dev_key_provider(lambda _t: "jwks", lambda _t: "dev")
    with_kid = pyjwt.encode({"sub": "x"}, key, algorithm="RS256", headers={"kid": "k1"})
    without = pyjwt.encode({"sub": "x"}, key, algorithm="RS256")
    assert (provider(with_kid), provider(without), provider("garbage")) == ("jwks", "dev", "dev")


def test_the_postgres_broker_needs_its_shared_database():
    assert ServiceSettings(service_name="x", _env_file=None).broker == "rabbitmq"
    with pytest.raises(ValidationError, match="EVENTS_DATABASE_URL"):
        ServiceSettings(service_name="x", broker="postgres", _env_file=None)
    ok = ServiceSettings(
        service_name="x",
        broker="postgres",
        events_database_url="postgresql+psycopg://e:e@h/events",
        _env_file=None,
    )
    assert ok.broker == "postgres"


def test_shop_subdomains_get_their_own_cors_rule_but_never_every_origin():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from gnango_web.app import create_app

    pattern = r"https://[a-z0-9-]+\.gnango\.test"
    settings = ServiceSettings(service_name="x", cors_origin_regex=pattern, _env_file=None)
    app: FastAPI = create_app(settings=settings, routers=[], token_verifier=None, cache=None)
    with TestClient(app) as c:
        for origin, allowed in (
            ("https://awa.gnango.test", True),
            ("https://evil.example", False),
            ("https://awa.gnango.test.evil.example", False),
        ):
            r = c.options("/health", headers={"Origin": origin, "Access-Control-Request-Method": "GET"})
            assert (r.headers.get("access-control-allow-origin") == origin) is allowed, origin
    for bad in (".*", "(", "*"):
        with pytest.raises(ValidationError):
            ServiceSettings(service_name="x", cors_origin_regex=bad, _env_file=None)
