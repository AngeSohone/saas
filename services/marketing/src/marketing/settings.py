from __future__ import annotations

from gnango_web.settings import ServiceSettings
from pydantic import SecretStr, model_validator


class MarketingSettings(ServiceSettings):
    service_name: str = "marketing"
    storefront_url: str = "http://localhost:5173"  # payment pages: <storefront>/p/<shop>/<product>
    social_sandbox: bool | None = None  # None: on in dev only
    # Fernet keys sealing each shop's network access token (comma-separated, newest first, for rotation).
    # Generate one: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    social_encryption_keys: SecretStr = SecretStr("")
    meta_graph_version: str = "v21.0"
    # where the networks send the owner back after signing in: <WEB_APP_URL>/connect/callback
    web_app_url: str = "http://localhost:5173"
    # "Sign in with Facebook / TikTok" (owners prove which catalogue / shop is theirs). Gnango's own apps;
    # from the secret store in k8s. Unset: that network's sign-in is off.
    meta_app_id: str | None = None
    meta_app_secret: SecretStr | None = None
    # Gnango's own Business Manager id: each catalogue the owner links is shared with it during sign-in
    meta_business_id: str | None = None
    tiktok_app_key: str | None = None
    tiktok_app_secret: SecretStr | None = None
    tiktok_service_id: str | None = None
    # What TikTok Shop requires for every product and Gnango does not know: the parcel's weight and size.
    # Platform defaults; the owner can correct a product in the TikTok Seller Center.
    tiktok_default_weight_grams: int = 500
    tiktok_default_length_cm: int = 20
    tiktok_default_width_cm: int = 15
    tiktok_default_height_cm: int = 10
    # signs the sign-in state and selection ticket (any long random string; same on every replica)
    social_state_key: SecretStr = SecretStr("")

    @model_validator(mode="after")
    def _sandbox_only_in_dev(self) -> MarketingSettings:
        if self.social_sandbox is None:
            self.social_sandbox = self.environment == "dev"
        elif self.social_sandbox and self.environment != "dev":
            raise ValueError("SOCIAL_SANDBOX publishes nothing: it is refused outside dev")
        return self

    @model_validator(mode="after")
    def _encryption_keys(self) -> MarketingSettings:
        from marketing.infrastructure.secrets import DEV_KEY

        keys = self.encryption_keys
        if not keys:
            if self.environment != "dev":
                raise ValueError("SOCIAL_ENCRYPTION_KEYS is required outside dev")
            self.social_encryption_keys = SecretStr(DEV_KEY)
        elif self.environment != "dev" and DEV_KEY in keys:
            raise ValueError("SOCIAL_ENCRYPTION_KEYS must not contain the dev key outside dev")
        return self

    @property
    def encryption_keys(self) -> list[str]:
        raw = self.social_encryption_keys.get_secret_value()
        return [k.strip() for k in raw.split(",") if k.strip()]

    @model_validator(mode="after")
    def _state_key(self) -> MarketingSettings:
        if not self.social_state_key.get_secret_value():
            if self.environment != "dev":
                raise ValueError("SOCIAL_STATE_KEY is required outside dev (a long random string)")
            self.social_state_key = SecretStr("dev-only-state-key-not-a-secret")
        return self
