"""Stripe Connect: card and Apple Pay payments, received on the shop's own connected account.

Direct charges: a Checkout Session is created *on the shop's connected account* (header `Stripe-Account`), so
the money goes to the shop; Gnango only holds the platform key. Stripe Checkout offers Apple Pay and Google
Pay by itself on compatible devices. The confirmation arrives on a signed webhook (`routes_public`), never
from the browser's return to the success page.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import time
from collections.abc import Callable
from typing import Any

import httpx
from gnango_web.errors import UpstreamError

from sales.application.ports import Checkout
from sales.domain.model import Order, Payment, PaymentMethod, ShopProfile

log = logging.getLogger(__name__)
TIMEOUT = httpx.Timeout(15.0)
CHECKOUT_LIFETIME_SECONDS = 30 * 60  # Stripe's minimum


class StripeGateway:
    def __init__(
        self,
        secret_key: str,
        web_app_url: str,
        *,
        api_url: str = "https://api.stripe.com",
        client: Callable[[], httpx.Client] | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._key, self._web, self._api = secret_key, web_app_url.rstrip("/"), api_url.rstrip("/")
        self._client = client or (lambda: httpx.Client(timeout=TIMEOUT))
        self._clock = clock

    def available(self, method: PaymentMethod) -> bool:
        return method is PaymentMethod.CARD

    def start(self, payment: Payment, order: Order, shop: ShopProfile) -> Checkout:
        if not shop.stripe_account_id:
            raise UpstreamError("this shop's Stripe account is not known yet", code="PAYMENT_UNAVAILABLE")
        page = f"{self._web}/o/{order.token}"
        meta = {"payment_id": str(payment.id), "shop_id": str(payment.shop_id), "order_id": str(order.id)}
        form: dict[str, Any] = {
            "mode": "payment",
            "phone_number_collection[enabled]": "true",  # who paid: the customer book learns it
            "billing_address_collection": "auto",
            "success_url": page,
            "cancel_url": page,
            "client_reference_id": str(payment.id),
            "expires_at": int(self._clock()) + CHECKOUT_LIFETIME_SECONDS,
            "line_items[0][quantity]": 1,
            "line_items[0][price_data][currency]": payment.amount.currency.value.lower(),
            "line_items[0][price_data][unit_amount]": payment.amount.amount_minor,
            "line_items[0][price_data][product_data][name]": f"{shop.name} · {order.number}"[:250],
        }
        for key, value in meta.items():
            form[f"metadata[{key}]"] = value
            form[f"payment_intent_data[metadata][{key}]"] = value
        try:
            with self._client() as http:
                response = http.post(
                    f"{self._api}/v1/checkout/sessions",
                    data=form,
                    headers={
                        "Authorization": f"Bearer {self._key}",
                        "Stripe-Account": shop.stripe_account_id,
                        "Idempotency-Key": f"checkout-{payment.id}",
                    },
                )
        except httpx.HTTPError as e:
            log.warning("stripe unreachable for payment %s: %s", payment.id, e)
            raise UpstreamError(
                "the card payment service is unreachable: try again", code="PAYMENT_PROVIDER_ERROR"
            ) from e
        body = _json(response)
        if response.status_code >= 400 or not body.get("url") or not body.get("id"):
            message = str((body.get("error") or {}).get("message") or f"HTTP {response.status_code}")[:200]
            log.warning("stripe refused a checkout for payment %s: %s", payment.id, message)
            raise UpstreamError(
                "the card payment service refused this payment", code="PAYMENT_PROVIDER_ERROR"
            )
        return Checkout(provider_ref=str(body["id"]), checkout_url=str(body["url"]))


def _json(response: httpx.Response) -> dict[str, Any]:
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


class RoutingGateway:
    """One gateway per online method; a method without one is simply not offered."""

    def __init__(self, gateways: dict[PaymentMethod, Any]) -> None:
        self._by_method = gateways

    def gateway_for(self, method: PaymentMethod) -> Any:
        return self._by_method.get(method)

    def available(self, method: PaymentMethod) -> bool:
        gateway = self._by_method.get(method)
        return bool(gateway and gateway.available(method))

    def start(self, payment: Payment, order: Order, shop: ShopProfile) -> Checkout:
        return self._by_method[payment.method].start(payment, order, shop)  # type: ignore[no-any-return]


# --- webhook signature -------------------------------------------------------------------------------------
def verify_signature(
    payload: bytes, header: str, secret: str, *, now: float | None = None, tolerance: int = 300
) -> bool:
    """`Stripe-Signature: t=<unix>,v1=<hmac>[,v1=…]`: HMAC-SHA256 of `<t>.<payload>`, recent enough."""
    parts = [p.partition("=") for p in header.split(",")]
    stamp = next((v for k, _, v in parts if k.strip() == "t"), "")
    signatures = [v for k, _, v in parts if k.strip() == "v1"]
    if not stamp.isdigit() or not signatures:
        return False
    if abs((time.time() if now is None else now) - int(stamp)) > tolerance:
        return False
    expected = hmac.new(secret.encode(), f"{stamp}.".encode() + payload, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, s) for s in signatures)
