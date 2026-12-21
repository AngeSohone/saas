from __future__ import annotations

from gnango_web.settings import ServiceSettings
from pydantic import SecretStr, model_validator


class SalesSettings(ServiceSettings):
    service_name: str = "sales"
    web_app_url: str = "http://localhost:5173"  # sandbox checkout pages: <web>/pay/sandbox/<payment>
    # Per-shop subdomains: "https://{slug}.example.com" (dev: "http://{slug}.localhost:5173"). Unset: a shop's
    # catalogue link stays <web>/c/<shop id>. SHOP_DOMAIN (example.com) is what the TLS "ask" check accepts.
    shop_url_template: str | None = None
    shop_domain: str | None = None
    payments_sandbox: bool | None = None  # None: on in dev only
    # Stripe Connect (cards, Apple Pay): the platform's secret key and the signing secret of its webhook
    # endpoint "events on connected accounts"; from the secret store in k8s. Unset: card payment is off.
    stripe_secret_key: SecretStr | None = None
    stripe_webhook_secret: SecretStr | None = None
    stripe_api_url: str = "https://api.stripe.com"
    # PayPal for Partners (owners connect their PayPal business account in the app): the platform's REST app
    # and the id of its webhook ("Checkout order approved", "Payment capture completed/denied"), pointing at
    # /api/v1/public/webhooks/paypal. Sandbox: PAYPAL_API_URL=https://api-m.sandbox.paypal.com
    paypal_client_id: str | None = None
    paypal_client_secret: SecretStr | None = None
    paypal_webhook_id: str | None = None
    paypal_attribution_id: str = ""  # the BN code PayPal gives partners, optional
    paypal_api_url: str = "https://api-m.paypal.com"
    # BCEAO SPI through YOUR participant (the bank / PSP that gives Gnango access to the instant payment
    # system). Every value below is a PLACEHOLDER: replace it with what the participant gives you, and adapt
    # `sales/infrastructure/spi.py` (the only file that knows its API) to the participant's real contract.
    # SPI is offered only when the URL, the client id/secret and the webhook secret are all set.
    spi_api_url: str = "https://spi-participant.example/api/v1"
    spi_token_url: str = "https://spi-participant.example/oauth/token"  # noqa: S105 (an address, not a secret)
    spi_client_id: str | None = None
    spi_client_secret: SecretStr | None = None
    spi_webhook_secret: SecretStr | None = None
    spi_participant_code: str = "PARTICIPANT-CODE"  # Gnango's own identifier at the participant
    spi_payment_ttl_seconds: int = 1200  # how long a payment request stays payable (the order hold)

    # WhatsApp Business Cloud API (Gnango's own number): the opt-in request (a template approved by Meta, see
    # docs/integrations/whatsapp-consent-template.md) and the webhook that receives the answers. Unset: the
    # shop can still record consent by hand, but cannot send the request.
    whatsapp_phone_number_id: str | None = None
    whatsapp_access_token: SecretStr | None = None
    whatsapp_app_secret: SecretStr | None = None  # signs the webhook (X-Hub-Signature-256)
    whatsapp_verify_token: SecretStr | None = None  # the handshake when the webhook is registered
    whatsapp_optin_template: str = "gnango_optin"
    whatsapp_news_template: str = "gnango_news"  # the product announcement, to customers who said yes
    # Email to Europe customers (order received, shipped): any SMTP provider. Unset: nothing is sent.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_sender: str = "Gnango <no-reply@gnango.app>"
    smtp_starttls: bool = True
    public_api_url: str | None = None  # the API's public address: links in news carry a preview card
    whatsapp_api_url: str = "https://graph.facebook.com/v21.0"

    @model_validator(mode="after")
    def _sandbox_only_in_dev(self) -> SalesSettings:
        if self.payments_sandbox is None:
            self.payments_sandbox = self.environment == "dev"
        elif self.payments_sandbox and self.environment != "dev":
            raise ValueError("PAYMENTS_SANDBOX confirms payments without money: it is refused outside dev")
        return self
