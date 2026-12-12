"""Platform integrations: the credentials Gnango itself holds for payment and social-network APIs.

Configured by platform admins only (docs/architecture/security.md#permissions). These are platform-level
settings: the Stripe Connect platform account, the BCEAO SPI participant API, the Meta app (Facebook,
Instagram), the WhatsApp Business Platform and the TikTok Shop partner app. Shops later *connect* to them
(Stripe Express onboarding, Facebook Login for Business…); that per-shop link is not configured here.

The domain never sees a secret in clear after validation: the application layer checks the plaintext
against the field rules, then seals it (`SealedSecret`) before handing it to the aggregate.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid5

from gnango_kernel.errors import DomainError
from gnango_kernel.events import AggregateRoot
from gnango_kernel.markets import UEMOA_COUNTRIES

from account.domain.events import PlatformIntegrationConfigured

#: `shop_id` of platform-level events (they belong to no shop).
PLATFORM_ID = UUID(int=0)
_NAMESPACE = UUID("6b1f7c1e-2f43-4c55-9a0e-6f1c2d9b0a10")


class InvalidIntegration(DomainError):
    code = "INVALID_INTEGRATION_SETTING"


class IntegrationIncomplete(DomainError):
    code = "INTEGRATION_INCOMPLETE"


class IntegrationKind(StrEnum):
    PAYMENT = "payment"
    SOCIAL = "social"


class Provider(StrEnum):
    STRIPE = "stripe"
    SPI = "spi"
    META = "meta"
    WHATSAPP = "whatsapp"
    TIKTOK_SHOP = "tiktok_shop"


class IntegrationEnvironment(StrEnum):
    SANDBOX = "sandbox"
    PRODUCTION = "production"


@dataclass(frozen=True)
class FieldSpec:
    name: str
    secret: bool = False
    required: bool = True
    pattern: str | None = None  # full match, on the trimmed value
    max_length: int = 512

    def check(self, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise InvalidIntegration(f"{self.name} is empty", field=self.name)
        if len(cleaned) > self.max_length or any(ord(c) < 32 for c in cleaned):
            raise InvalidIntegration(f"{self.name} is not a valid value", field=self.name)
        if self.pattern and not re.fullmatch(self.pattern, cleaned):
            raise InvalidIntegration(f"{self.name} has an unexpected format", field=self.name)
        return cleaned


_HTTPS_URL = r"https://[A-Za-z0-9.-]+(:\d+)?(/[^\s]*)?"
_DIGITS = r"\d{5,25}"
_TOKEN = r"[A-Za-z0-9._~+/=:-]{8,512}"  # noqa: S105  (a format, not a secret)


@dataclass(frozen=True)
class ProviderSpec:
    provider: Provider
    kind: IntegrationKind
    fields: tuple[FieldSpec, ...]
    #: markets served (ADR-0010); informational for the console
    markets: tuple[str, ...] = ("uemoa", "europe", "rest_of_world")

    def field(self, name: str) -> FieldSpec:
        for f in self.fields:
            if f.name == name:
                return f
        raise InvalidIntegration(f"unknown field {name!r} for {self.provider}", field=name)


SPECS: dict[Provider, ProviderSpec] = {
    s.provider: s
    for s in (
        ProviderSpec(
            Provider.STRIPE,
            IntegrationKind.PAYMENT,
            (
                FieldSpec("publishable_key", pattern=r"pk_(test|live)_[A-Za-z0-9]{10,}"),
                FieldSpec("secret_key", secret=True, pattern=r"(sk|rk)_(test|live)_[A-Za-z0-9]{10,}"),
                FieldSpec("webhook_secret", secret=True, pattern=r"whsec_[A-Za-z0-9]{10,}"),
                FieldSpec("connect_client_id", required=False, pattern=r"ca_[A-Za-z0-9]{10,}"),
            ),
            markets=("europe", "rest_of_world"),
        ),
        ProviderSpec(
            Provider.SPI,
            IntegrationKind.PAYMENT,
            (
                FieldSpec("participant_name", max_length=120),
                FieldSpec("api_base_url", pattern=_HTTPS_URL),
                FieldSpec("client_id", max_length=200),
                FieldSpec("client_secret", secret=True),
                FieldSpec("merchant_id", max_length=120),
                FieldSpec("webhook_secret", secret=True),
                FieldSpec("countries", pattern=r"[A-Z]{2}(,[A-Z]{2})*"),
            ),
            markets=("uemoa",),
        ),
        ProviderSpec(
            Provider.META,
            IntegrationKind.SOCIAL,
            (
                FieldSpec("app_id", pattern=_DIGITS),
                FieldSpec("app_secret", secret=True, pattern=r"[a-f0-9]{32}"),
                FieldSpec("graph_api_version", pattern=r"v\d{1,2}\.0"),
                FieldSpec("webhook_verify_token", secret=True, pattern=_TOKEN),
            ),
        ),
        ProviderSpec(
            Provider.WHATSAPP,
            IntegrationKind.SOCIAL,
            (
                FieldSpec("business_account_id", pattern=_DIGITS),
                FieldSpec("phone_number_id", pattern=_DIGITS),
                FieldSpec("access_token", secret=True, pattern=_TOKEN),
                FieldSpec("app_secret", secret=True, pattern=r"[a-f0-9]{32}"),
                FieldSpec("webhook_verify_token", secret=True, pattern=_TOKEN),
            ),
        ),
        ProviderSpec(
            Provider.TIKTOK_SHOP,
            IntegrationKind.SOCIAL,
            (
                FieldSpec("app_key", pattern=r"[A-Za-z0-9]{6,64}"),
                FieldSpec("app_secret", secret=True, pattern=r"[A-Za-z0-9]{16,128}"),
                FieldSpec("service_id", required=False, pattern=r"\d{5,30}"),
                FieldSpec("api_base_url", pattern=_HTTPS_URL),
            ),
        ),
    )
}


def mask(value: str) -> str:
    """What the console may show of a secret: a known prefix (`sk_test_`) and the last 4 characters."""
    prefix = re.match(r"^[a-z]{2,6}_(test_|live_)?", value)
    tail = value[-4:] if len(value) >= 12 else ""
    return f"{prefix.group(0) if prefix else ''}…{tail}"


@dataclass(frozen=True)
class SealedSecret:
    """A secret encrypted by the application's SecretBox, with its masked hint."""

    ciphertext: bytes
    hint: str


def check_value(provider: Provider, name: str, value: str, environment: IntegrationEnvironment) -> str:
    """Validate a plaintext value (field format + cross rules); returns the cleaned value."""
    spec = SPECS[provider].field(name)
    cleaned = spec.check(value)
    if provider is Provider.STRIPE and name in ("publishable_key", "secret_key"):
        live = "_live_" in cleaned
        if live != (environment is IntegrationEnvironment.PRODUCTION):
            raise InvalidIntegration(
                f"{name} is a {'live' if live else 'test'} key but the environment is {environment}",
                field=name,
            )
    if provider is Provider.SPI and name == "countries":
        unknown = set(cleaned.split(",")) - set(UEMOA_COUNTRIES)
        if unknown:
            raise InvalidIntegration(f"SPI only covers {', '.join(sorted(UEMOA_COUNTRIES))}", field=name)
    return cleaned


@dataclass(eq=False)
class PlatformIntegration(AggregateRoot):
    provider: Provider
    environment: IntegrationEnvironment = IntegrationEnvironment.SANDBOX
    enabled: bool = False
    settings: dict[str, str] = field(default_factory=dict)
    secrets: dict[str, SealedSecret] = field(default_factory=dict)
    version: int = 0  # 0 = never saved
    updated_at: datetime | None = None
    updated_by: UUID | None = None

    @property
    def id(self) -> UUID:
        return uuid5(_NAMESPACE, self.provider.value)

    @property
    def spec(self) -> ProviderSpec:
        return SPECS[self.provider]

    @property
    def missing(self) -> list[str]:
        """Required fields not set yet."""
        return [
            f.name
            for f in self.spec.fields
            if f.required and not (self.secrets.get(f.name) if f.secret else self.settings.get(f.name))
        ]

    def configure(
        self,
        *,
        by: UUID,
        at: datetime,
        environment: IntegrationEnvironment | None = None,
        settings: dict[str, str | None] | None = None,
        secrets: dict[str, SealedSecret | None] | None = None,
        enabled: bool | None = None,
    ) -> None:
        """Apply a partial change. `None` as a value clears an optional field; values are pre-validated."""
        changed: list[str] = []
        if environment is not None and environment is not self.environment:
            self.environment = environment
            changed.append("environment")
        for name, value in (settings or {}).items():
            spec = self.spec.field(name)
            if spec.secret:
                raise InvalidIntegration(f"{name} is a secret", field=name)
            self._apply(self.settings, spec, value, changed)
        for name, sealed in (secrets or {}).items():
            spec = self.spec.field(name)
            if not spec.secret:
                raise InvalidIntegration(f"{name} is not a secret", field=name)
            self._apply(self.secrets, spec, sealed, changed)
        self._check_environment()
        if enabled is not None and enabled is not self.enabled:
            self.enabled = enabled
            changed.append("enabled")
        if self.enabled and self.missing:
            raise IntegrationIncomplete(
                f"cannot enable {self.provider}: missing {', '.join(self.missing)}", missing=self.missing
            )
        if not changed:
            return
        self.updated_at, self.updated_by = at, by
        self.record(
            PlatformIntegrationConfigured(
                shop_id=PLATFORM_ID,
                aggregate_id=self.id,
                aggregate_version=self.version + 1,
                provider=self.provider.value,
                environment=self.environment.value,
                enabled=self.enabled,
                changed_fields=changed,
                by=by,
            )
        )

    @staticmethod
    def _apply(target: dict, spec: FieldSpec, value: object, changed: list[str]) -> None:  # type: ignore[type-arg]
        if value is None:
            if spec.required:
                raise InvalidIntegration(f"{spec.name} is required and cannot be cleared", field=spec.name)
            if target.pop(spec.name, None) is not None:
                changed.append(spec.name)
            return
        if target.get(spec.name) != value:
            target[spec.name] = value
            changed.append(spec.name)

    def _check_environment(self) -> None:
        """Stripe keys must all match the environment (test keys in sandbox, live keys in production)."""
        if self.provider is not Provider.STRIPE:
            return
        want_live = self.environment is IntegrationEnvironment.PRODUCTION
        publishable = self.settings.get("publishable_key")
        secret = self.secrets.get("secret_key")
        for name, text in (("publishable_key", publishable), ("secret_key", secret.hint if secret else None)):
            if text and ("_live_" in text) != want_live:
                raise InvalidIntegration(
                    f"{name} does not match the {self.environment} environment: enter the matching key",
                    field=name,
                )
