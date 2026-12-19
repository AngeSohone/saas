from datetime import UTC, datetime

import pytest
from account.application.integrations import ConfigureIntegration, ListIntegrations, LoadCredentials, Operator
from account.domain.integrations import (
    IntegrationEnvironment,
    IntegrationIncomplete,
    InvalidIntegration,
    Provider,
    mask,
)
from account.infrastructure.memory import InMemoryAccountUow
from account.infrastructure.secrets import FernetSecretBox, SecretUnreadable
from account.settings import AccountSettings
from cryptography.fernet import Fernet
from gnango_kernel.clock import FixedClock
from gnango_kernel.errors import PermissionDenied, VersionConflict
from gnango_kernel.ids import new_id

ADMIN = Operator(new_id(), is_admin=True)
OWNER = Operator(new_id(), is_admin=False)
STRIPE_TEST = {
    "settings": {"publishable_key": "pk_test_51AbcdefGHIJ"},
    "secrets": {"secret_key": "sk_test_51AbcdefGHIJ4242", "webhook_secret": "whsec_abcdefghijkl"},
}


@pytest.fixture
def uow():
    return InMemoryAccountUow()


@pytest.fixture
def box():
    return FernetSecretBox([Fernet.generate_key().decode()])


@pytest.fixture
def configure(uow, box):
    return ConfigureIntegration(uow, box, FixedClock(datetime(2026, 12, 4, tzinfo=UTC)))


def test_only_platform_admins_see_or_change_integrations(uow, configure):
    with pytest.raises(PermissionDenied):
        ListIntegrations(uow)(OWNER)
    with pytest.raises(PermissionDenied):
        configure(OWNER, "stripe", expected_version=None, **STRIPE_TEST)


def test_every_provider_is_listed_even_before_configuration(uow):
    listed = ListIntegrations(uow)(ADMIN)
    assert [i.provider for i in listed] == list(Provider)
    assert all(i.version == 0 and not i.enabled for i in listed)


def test_secrets_are_sealed_masked_and_absent_from_the_audit_event(uow, box, configure):
    stripe = configure(ADMIN, "stripe", expected_version=None, enabled=True, **STRIPE_TEST)
    assert stripe.enabled and stripe.version == 1
    sealed = stripe.secrets["secret_key"]
    assert b"sk_test" not in sealed.ciphertext and box.open(sealed.ciphertext) == "sk_test_51AbcdefGHIJ4242"
    assert sealed.hint == "sk_test_…4242"
    event = uow.published[-1]
    assert event.TYPE == "account.platform_integration.configured.v1"
    assert "sk_test" not in str(event.payload()) and "whsec" not in str(event.payload())
    assert set(event.payload()["changed_fields"]) >= {"secret_key", "webhook_secret", "enabled"}


def test_cannot_enable_until_every_required_field_is_set(configure):
    with pytest.raises(IntegrationIncomplete) as error:
        configure(ADMIN, "meta", expected_version=None, settings={"app_id": "1234567890"}, enabled=True)
    assert "app_secret" in error.value.details["missing"]


def test_field_formats_and_market_rules_are_checked(configure):
    with pytest.raises(InvalidIntegration):
        configure(ADMIN, "stripe", expected_version=None, secrets={"secret_key": "not-a-key"})
    with pytest.raises(InvalidIntegration):  # SPI only covers the five UEMOA countries
        configure(ADMIN, "spi", expected_version=None, settings={"countries": "SN,FR"})
    with pytest.raises(InvalidIntegration):  # provider API must be https
        configure(ADMIN, "spi", expected_version=None, settings={"api_base_url": "http://bank.example"})
    with pytest.raises(InvalidIntegration):
        configure(ADMIN, "stripe", expected_version=None, settings={"unknown": "x"})


def test_stripe_keys_must_match_the_environment(configure):
    with pytest.raises(InvalidIntegration):
        configure(
            ADMIN,
            "stripe",
            expected_version=None,
            environment=IntegrationEnvironment.PRODUCTION,
            **STRIPE_TEST,
        )
    configure(ADMIN, "stripe", expected_version=None, **STRIPE_TEST)
    with pytest.raises(InvalidIntegration):  # switching to production while test keys are stored
        configure(ADMIN, "stripe", expected_version=1, environment=IntegrationEnvironment.PRODUCTION)


def test_optimistic_locking_and_keeping_secrets_on_partial_updates(configure, box, uow):
    configure(ADMIN, "stripe", expected_version=None, **STRIPE_TEST)
    with pytest.raises(VersionConflict):
        configure(ADMIN, "stripe", expected_version=0, settings={"connect_client_id": "ca_abcdefghijkl"})
    updated = configure(
        ADMIN, "stripe", expected_version=1, settings={"connect_client_id": "ca_abcdefghijkl"}
    )
    assert updated.version == 2 and box.open(updated.secrets["secret_key"].ciphertext).startswith("sk_test")
    cleared = configure(ADMIN, "stripe", expected_version=2, settings={"connect_client_id": None})
    assert "connect_client_id" not in cleared.settings
    with pytest.raises(InvalidIntegration):  # required secrets cannot be cleared
        configure(ADMIN, "stripe", expected_version=3, secrets={"secret_key": None})


def test_adapters_get_decrypted_credentials_of_enabled_integrations_only(uow, box, configure):
    configure(ADMIN, "stripe", expected_version=None, **STRIPE_TEST)
    assert LoadCredentials(uow, box)(Provider.STRIPE) is None
    configure(ADMIN, "stripe", expected_version=1, enabled=True)
    creds = LoadCredentials(uow, box)(Provider.STRIPE)
    assert creds == {
        "publishable_key": "pk_test_51AbcdefGHIJ",
        "secret_key": "sk_test_51AbcdefGHIJ4242",
        "webhook_secret": "whsec_abcdefghijkl",
        "environment": "sandbox",
    }


def test_key_rotation_reads_old_secrets_and_refuses_unknown_keys():
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    token = FernetSecretBox([old]).seal("s3cret-value")
    rotated = FernetSecretBox([new, old])
    assert rotated.open(token) == "s3cret-value"
    assert FernetSecretBox([new]).open(rotated.rotate(token)) == "s3cret-value"
    with pytest.raises(SecretUnreadable):
        FernetSecretBox([new]).open(token)


def test_masking_never_shows_more_than_a_prefix_and_four_characters():
    assert mask("whsec_abcdefghijkl1234") == "whsec_…1234"
    assert mask("short") == "…"
    assert mask("EAAG" + "x" * 40 + "9876") == "…9876"


def test_encryption_keys_are_mandatory_outside_dev():
    assert AccountSettings(environment="dev").encryption_keys  # dev key by default
    with pytest.raises(ValueError):
        AccountSettings(environment="prod")
    key = Fernet.generate_key().decode()
    prod = AccountSettings(
        environment="prod", integrations_encryption_keys=key, portfolio_link_secret="p" * 32
    )
    assert prod.encryption_keys == [key]
