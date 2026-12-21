from __future__ import annotations

from typing import Literal

from gnango_web.settings import ServiceSettings
from pydantic import SecretStr, model_validator

from account.infrastructure.secrets import DEV_KEY


class AccountSettings(ServiceSettings):
    service_name: str = "account"
    invitation_ttl_days: int = 7
    web_app_url: str = "http://localhost:5173"
    min_supported_app_version: str = "1.0.0"
    # Fernet keys encrypting platform integration secrets, comma-separated, newest first (rotation).
    # Generate one: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    integrations_encryption_keys: SecretStr = SecretStr("")
    # PayPal for Partners (owners connect their PayPal business account): the platform's REST app.
    # Sandbox: PAYPAL_API_URL=https://api-m.sandbox.paypal.com
    paypal_client_id: str = ""
    paypal_client_secret: SecretStr = SecretStr("")
    paypal_partner_id: str = ""  # the platform's own PayPal merchant id
    paypal_api_url: str = "https://api-m.paypal.com"
    # Off: platform admins create shops and invite their owner. On: anyone signed in may create a shop.
    self_service_shops: bool = False
    # Dev only: online subscription payments go to a fake checkout page of the web app (no real money).
    # Unset: on in dev, off elsewhere. Refused outside dev.
    payments_sandbox: bool | None = None

    # Private portfolio: links to it are signed with this secret and expire after 24 h.
    # Dev has a built-in one; elsewhere it must be set (32+ characters).
    # Generate: python -c "import secrets; print(secrets.token_urlsafe(48))"
    portfolio_link_secret: SecretStr = SecretStr("")
    portfolio_name: str = "Ange SOHONE"
    portfolio_email: str = "me@gnango.com"
    portfolio_calendly_url: str = ""  # your Calendly page; empty: no booking section

    # Invitation emails: any SMTP provider. No SMTP_HOST: nothing is sent, the API only returns the link.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_sender: str = "Gnango <no-reply@gnango.app>"
    # starttls (port 587), ssl (implicit TLS, port 465) or none (dev relays such as Mailpit only).
    smtp_security: Literal["starttls", "ssl", "none"] = "starttls"

    # Sign-in accounts for invited owners: Keycloak Admin API through the `gnango-account` service account.
    # Unset: nothing is created, the owner needs an account made by hand.
    # Set: the invitation e-mail carries a temporary password, changed at first sign-in.
    keycloak_url: str | None = None  # base URL reachable from this service, e.g. https://auth.gnango.com
    keycloak_realm: str = "gnango"
    keycloak_admin_client_id: str = "gnango-account"
    keycloak_admin_client_secret: SecretStr | None = None

    @model_validator(mode="after")
    def _encryption_keys(self) -> AccountSettings:
        keys = self.encryption_keys
        if self.environment == "dev" and not keys:
            self.integrations_encryption_keys = SecretStr(DEV_KEY)
        elif not keys or DEV_KEY in keys:
            raise ValueError("INTEGRATIONS_ENCRYPTION_KEYS must be set (and not the dev key) outside dev")
        secret = self.portfolio_link_secret.get_secret_value()
        if self.environment == "dev" and not secret:
            self.portfolio_link_secret = SecretStr("dev-only-portfolio-link-secret-do-not-use-in-prod")
        elif len(secret) < 32:
            raise ValueError("PORTFOLIO_LINK_SECRET must be set (32+ characters) outside dev")
        if (
            self.smtp_security == "none"
            and self.environment != "dev"
            and self.smtp_host not in (None, "mailpit")
        ):
            raise ValueError("SMTP_SECURITY=none sends passwords in clear: it is refused outside dev")
        if self.payments_sandbox is None:
            self.payments_sandbox = self.environment == "dev"
        elif self.payments_sandbox and self.environment != "dev":
            raise ValueError("PAYMENTS_SANDBOX takes no real money: it is refused outside dev")
        return self

    @property
    def portfolio_secret(self) -> bytes:
        return self.portfolio_link_secret.get_secret_value().encode()

    @property
    def encryption_keys(self) -> list[str]:
        return [
            k.strip() for k in self.integrations_encryption_keys.get_secret_value().split(",") if k.strip()
        ]
