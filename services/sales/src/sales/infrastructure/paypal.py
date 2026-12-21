"""PayPal for Partners: payments received on the shop's own PayPal business account.

The owner connected their account through Gnango (account-service, PayPal's sign-up page); we hold only the
platform's REST credentials and the shop's merchant id. A PayPal order is created for that merchant
(`payee`, with the `PayPal-Auth-Assertion` header), the customer approves it on PayPal, and a signed webhook
tells us: we capture the order, and the sale is confirmed by PayPal itself, never by the browser.
PayPal has no CFA franc: only EUR and USD shops are offered it.
"""

from __future__ import annotations

import base64
import json
import logging
from collections.abc import Callable, Mapping
from typing import Any

import httpx
from gnango_web.errors import UpstreamError

from sales.application.ports import Checkout
from sales.domain.model import Order, Payment, PaymentMethod, ShopProfile

log = logging.getLogger(__name__)
TIMEOUT = httpx.Timeout(15.0)
CURRENCIES = frozenset({"EUR", "USD"})


def _b64(data: dict[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")


class PayPalGateway:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        web_app_url: str,
        *,
        webhook_id: str = "",
        api_url: str = "https://api-m.paypal.com",
        attribution_id: str = "",
        client: Callable[[], httpx.Client] | None = None,
    ) -> None:
        self._id, self._secret, self._web = client_id, client_secret, web_app_url.rstrip("/")
        self._webhook_id, self._api, self._bn = webhook_id, api_url.rstrip("/"), attribution_id
        self._client = client or (lambda: httpx.Client(timeout=TIMEOUT))

    def available(self, method: PaymentMethod) -> bool:
        return method is PaymentMethod.PAYPAL_CHECKOUT

    # -- calls ---------------------------------------------------------------------------------------------
    def _send(
        self, method: str, path: str, *, merchant: str | None = None, body: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> tuple[int, dict[str, Any]]:  # fmt: skip
        try:
            with self._client() as http:
                token = http.post(
                    f"{self._api}/v1/oauth2/token", data={"grant_type": "client_credentials"},
                    auth=(self._id, self._secret),
                )  # fmt: skip
                access = token.json().get("access_token") if token.status_code < 400 else None
                if not access:
                    raise UpstreamError(
                        "PayPal refused the platform credentials", code="PAYMENT_PROVIDER_ERROR"
                    )
                headers = {"Authorization": f"Bearer {access}"}
                if merchant:  # act on behalf of the shop's account
                    headers["PayPal-Auth-Assertion"] = (
                        f"{_b64({'alg': 'none'})}.{_b64({'iss': self._id, 'payer_id': merchant})}."
                    )
                if self._bn:
                    headers["PayPal-Partner-Attribution-Id"] = self._bn
                if request_id:
                    headers["PayPal-Request-Id"] = request_id
                response = http.request(method, f"{self._api}{path}", json=body, headers=headers)
        except httpx.HTTPError as e:
            log.warning("paypal unreachable: %s", e)
            raise UpstreamError("PayPal is unreachable: try again", code="PAYMENT_PROVIDER_ERROR") from e
        try:
            data = response.json()
        except ValueError:
            data = {}
        return response.status_code, data if isinstance(data, dict) else {}

    def start(self, payment: Payment, order: Order, shop: ShopProfile) -> Checkout:
        merchant = shop.paypal_merchant_id
        currency = payment.amount.currency.value
        if not merchant or currency not in CURRENCIES:
            raise UpstreamError("PayPal is not available for this shop", code="PAYMENT_UNAVAILABLE")
        page = f"{self._web}/o/{order.token}"
        status, body = self._send(
            "POST",
            "/v2/checkout/orders",
            merchant=merchant,
            request_id=f"gnango-{payment.id}",
            body={
                "intent": "CAPTURE",
                "purchase_units": [
                    {
                        "reference_id": str(payment.id),
                        "custom_id": f"{payment.shop_id}:{payment.id}",
                        "description": f"{shop.name} · {order.number}"[:127],
                        "amount": {
                            "currency_code": currency,
                            "value": f"{payment.amount.to_decimal():.2f}",
                        },
                        "payee": {"merchant_id": merchant},
                    }
                ],
                "payment_source": {
                    "paypal": {
                        "experience_context": {
                            "brand_name": shop.name[:127],
                            "user_action": "PAY_NOW",
                            "shipping_preference": "NO_SHIPPING",
                            "return_url": page,
                            "cancel_url": page,
                        }
                    }
                },
            },
        )
        links = {x.get("rel"): x.get("href") for x in body.get("links", []) if isinstance(x, dict)}
        url = links.get("payer-action") or links.get("approve")
        if status >= 400 or not body.get("id") or not url:
            log.warning("paypal refused an order for payment %s: HTTP %s", payment.id, status)
            raise UpstreamError("PayPal refused this payment", code="PAYMENT_PROVIDER_ERROR")
        return Checkout(provider_ref=str(body["id"]), checkout_url=str(url))

    def capture(self, paypal_order_id: str, merchant: str) -> dict[str, Any]:
        """Take the money the customer approved. Returns PayPal's order (status COMPLETED when it worked)."""
        status, body = self._send(
            "POST",
            f"/v2/checkout/orders/{paypal_order_id}/capture",
            merchant=merchant,
            request_id=f"gnango-capture-{paypal_order_id}",
        )
        if status >= 400:
            log.warning("paypal capture of %s refused: HTTP %s", paypal_order_id, status)
            return {}
        return body

    def verify_webhook(self, headers: Mapping[str, str], event: dict[str, Any]) -> bool:
        """PayPal checks its own signature (the certificate is theirs): SUCCESS or nothing."""
        if not self._webhook_id:
            return False
        status, body = self._send(
            "POST",
            "/v1/notifications/verify-webhook-signature",
            body={
                "auth_algo": headers.get("paypal-auth-algo", ""),
                "cert_url": headers.get("paypal-cert-url", ""),
                "transmission_id": headers.get("paypal-transmission-id", ""),
                "transmission_sig": headers.get("paypal-transmission-sig", ""),
                "transmission_time": headers.get("paypal-transmission-time", ""),
                "webhook_id": self._webhook_id,
                "webhook_event": event,
            },
        )
        return status < 400 and body.get("verification_status") == "SUCCESS"
