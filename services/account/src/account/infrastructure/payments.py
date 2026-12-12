"""Payment providers for subscription payments.

Real SPI and Stripe adapters plug in here once the platform integrations hold live credentials (the
checkout session is created with the platform keys, confirmation arrives on a signed webhook). Until then:

- `SandboxGateway` (dev only, `PAYMENTS_SANDBOX`): the checkout is a page of the web app where the owner
  plays the provider and chooses "paid" or "failed". Refused outside dev by the settings.
- `NoGateway`: online payment is unavailable; the owner is told to contact Gnango, an admin records the
  payment.
"""

from __future__ import annotations

from account.application.ports import Checkout
from account.domain.billing import ONLINE, PaymentMethod, SubscriptionPayment


class SandboxGateway:
    def __init__(self, web_app_url: str) -> None:
        self._web = web_app_url.rstrip("/")

    def available(self, method: PaymentMethod) -> bool:
        return method in ONLINE

    def start(self, payment: SubscriptionPayment, *, shop_name: str) -> Checkout:
        return Checkout(
            provider_ref=f"sandbox_{payment.id.hex[:20]}",
            checkout_url=f"{self._web}/billing/sandbox/{payment.id}",
        )


class NoGateway:
    def available(self, method: PaymentMethod) -> bool:
        return False

    def start(self, payment: SubscriptionPayment, *, shop_name: str) -> Checkout:  # pragma: no cover
        raise RuntimeError("no payment provider configured")
