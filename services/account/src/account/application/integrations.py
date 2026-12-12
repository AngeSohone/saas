"""Platform integration use cases: platform admins only (Keycloak realm role `admin`)."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from gnango_kernel.clock import Clock
from gnango_kernel.errors import NotFound, PermissionDenied, VersionConflict

from account.application.ports import SecretBox, UowFactory
from account.domain.integrations import (
    SPECS,
    IntegrationEnvironment,
    PlatformIntegration,
    Provider,
    SealedSecret,
    check_value,
    mask,
)


@dataclass(frozen=True)
class Operator:
    """The person calling a platform (not shop) endpoint."""

    user_id: UUID
    is_admin: bool

    def require_admin(self) -> None:
        if not self.is_admin:
            raise PermissionDenied("platform integrations are managed by Gnango admins only")


def _provider(value: str) -> Provider:
    try:
        return Provider(value)
    except ValueError as exc:
        raise NotFound(f"unknown integration {value!r}") from exc


@dataclass(frozen=True)
class ListIntegrations:
    uow: UowFactory

    def __call__(self, operator: Operator) -> list[PlatformIntegration]:
        """Every supported provider, configured or not (unconfigured ones have version 0)."""
        operator.require_admin()
        with self.uow() as uow:
            stored = {i.provider: i for i in uow.integrations.all()}
        return [stored.get(p) or PlatformIntegration(provider=p) for p in SPECS]


@dataclass(frozen=True)
class GetIntegration:
    uow: UowFactory

    def __call__(self, operator: Operator, provider: str) -> PlatformIntegration:
        operator.require_admin()
        key = _provider(provider)
        with self.uow() as uow:
            return uow.integrations.get(key) or PlatformIntegration(provider=key)


@dataclass(frozen=True)
class ConfigureIntegration:
    uow: UowFactory
    box: SecretBox
    clock: Clock

    def __call__(
        self,
        operator: Operator,
        provider: str,
        *,
        expected_version: int | None,
        environment: IntegrationEnvironment | None = None,
        enabled: bool | None = None,
        settings: dict[str, str | None] | None = None,
        secrets: dict[str, str | None] | None = None,
    ) -> PlatformIntegration:
        operator.require_admin()
        key = _provider(provider)
        with self.uow() as uow:
            integration = uow.integrations.get(key)
            is_new = integration is None
            integration = integration or PlatformIntegration(provider=key)
            if expected_version is not None and expected_version != integration.version:
                raise VersionConflict(f"integration was modified (current version {integration.version})")
            target_env = environment or integration.environment
            # validate in clear, then seal: plaintext never reaches the aggregate or the database
            clean_settings = {
                n: None if v is None else check_value(key, n, v, target_env)
                for n, v in (settings or {}).items()
            }
            sealed: dict[str, SealedSecret | None] = {}
            for name, value in (secrets or {}).items():
                if value is None:
                    sealed[name] = None
                    continue
                cleaned = check_value(key, name, value, target_env)
                sealed[name] = SealedSecret(self.box.seal(cleaned), mask(cleaned))
            integration.configure(
                by=operator.user_id,
                at=self.clock.now(),
                environment=environment,
                settings=clean_settings,
                secrets=sealed,
                enabled=enabled,
            )
            if is_new:
                uow.integrations.add(integration)
            else:
                uow.integrations.save(integration)
            uow.commit()
        return integration


@dataclass(frozen=True)
class LoadCredentials:
    """Decrypted configuration of an *enabled* integration, for the adapters that call the provider
    (payment-service, marketing connectors) via a service-to-service endpoint. Never exposed to users."""

    uow: UowFactory
    box: SecretBox

    def __call__(self, provider: Provider) -> dict[str, str] | None:
        with self.uow() as uow:
            integration = uow.integrations.get(provider)
        if integration is None or not integration.enabled:
            return None
        values = dict(integration.settings)
        values.update({n: self.box.open(s.ciphertext) for n, s in integration.secrets.items()})
        return values | {"environment": integration.environment.value}
