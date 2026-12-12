"""Payment providers for customers' orders (ADR-0010: SPI in the UEMOA, Stripe elsewhere).

The real SPI and Stripe Connect adapters plug in here (checkout created with the shop's payout account,
confirmation on a signed webhook calling `ConfirmPayment`). Until then:

- `SandboxGateway` (dev only, `PAYMENTS_SANDBOX`): the checkout is a page of the web app where the customer
  plays the provider and chooses "paid" or "refused". Refused outside dev by the settings.
- `NoGateway`: online payment is unavailable; the payment page says so (sales in the shop still work).
"""

from __future__ import annotations

from sales.application.ports import Checkout
from sales.domain.model import ONLINE_METHODS, Order, Payment, PaymentMethod, ShopProfile


class SandboxGateway:
    def __init__(self, web_app_url: str) -> None:
        self._web = web_app_url.rstrip("/")

    def available(self, method: PaymentMethod) -> bool:
        return method in ONLINE_METHODS

    def start(self, payment: Payment, order: Order, shop: ShopProfile) -> Checkout:
        return Checkout(
            provider_ref=f"sandbox_{payment.id.hex[:20]}",
            checkout_url=f"{self._web}/pay/sandbox/{payment.id}?t={order.token}",
        )


class NoGateway:
    def available(self, method: PaymentMethod) -> bool:
        return False

    def start(self, payment: Payment, order: Order, shop: ShopProfile) -> Checkout:  # pragma: no cover
        raise RuntimeError("no payment provider configured")
