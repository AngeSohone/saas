"""PayPal for Partners: the owner connects their own PayPal business account (a few clicks on PayPal's page,
no copy-paste), and customers' payments then go straight to it, confirmed by PayPal itself.

Gnango (the partner) holds the platform credentials; the shop is identified by its PayPal merchant id, found
again from the `tracking_id` we gave PayPal (the shop id), never from what the browser says.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

import httpx
from gnango_web.errors import UpstreamError

log = logging.getLogger(__name__)
TIMEOUT = httpx.Timeout(15.0)


class PayPalConnect:
    def __init__(
        self,
        client_id: Callable[[], str | None],
        client_secret: Callable[[], str | None],
        partner_id: Callable[[], str | None],
        *,
        api_url: str = "https://api-m.paypal.com",
        client: Callable[[], httpx.Client] | None = None,
    ) -> None:
        self._id, self._secret, self._partner = client_id, client_secret, partner_id
        self._api = api_url.rstrip("/")
        self._client = client or (lambda: httpx.Client(timeout=TIMEOUT))

    @property
    def configured(self) -> bool:
        return bool(self._id() and self._secret() and self._partner())

    def _call(self, method: str, path: str, json: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self.configured:
            raise UpstreamError(
                "PayPal is not set up on the platform yet: contact Gnango", code="PAYMENT_UNAVAILABLE"
            )
        try:
            with self._client() as http:
                token = http.post(
                    f"{self._api}/v1/oauth2/token",
                    data={"grant_type": "client_credentials"},
                    auth=(str(self._id()), str(self._secret())),
                )
                access = token.json().get("access_token") if token.status_code < 400 else None
                if not access:
                    raise UpstreamError(
                        "PayPal refused the platform credentials", code="PAYMENT_PROVIDER_ERROR"
                    )
                response = http.request(
                    method, f"{self._api}{path}", json=json, headers={"Authorization": f"Bearer {access}"}
                )
        except httpx.HTTPError as e:
            log.warning("paypal unreachable: %s", e)
            raise UpstreamError("PayPal is unreachable: try again", code="PAYMENT_PROVIDER_ERROR") from e
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code >= 400 or not isinstance(body, dict):
            log.warning("paypal refused %s %s: %s", method, path, response.status_code)
            raise UpstreamError("PayPal refused the request", code="PAYMENT_PROVIDER_ERROR")
        return body

    def onboarding_link(self, *, shop_id: str, return_url: str) -> str:
        """PayPal's page where the owner signs in (or opens a business account) and agrees to be paid through
        Gnango. PayPal sends them back to `return_url`."""
        body = self._call(
            "POST",
            "/v2/customer/partner-referrals",
            {
                "tracking_id": shop_id,
                "partner_config_override": {"return_url": return_url, "return_url_description": "Gnango"},
                "operations": [
                    {
                        "operation": "API_INTEGRATION",
                        "api_integration_preference": {
                            "rest_api_integration": {
                                "integration_method": "PAYPAL",
                                "integration_type": "THIRD_PARTY",
                                "third_party_details": {"features": ["PAYMENT", "REFUND"]},
                            }
                        },
                    }
                ],
                "products": ["EXPRESS_CHECKOUT"],
                "legal_consents": [{"type": "SHARE_DATA_CONSENT", "granted": True}],
            },
        )
        link = next((x.get("href") for x in body.get("links", []) if x.get("rel") == "action_url"), None)
        if not link:
            raise UpstreamError("PayPal gave no sign-up page", code="PAYMENT_PROVIDER_ERROR")
        return str(link)

    def status(self, shop_id: str) -> tuple[str | None, bool]:
        """(the shop's PayPal merchant id, whether it can receive payments), from the tracking id."""
        body = self._call(
            "GET", f"/v1/customer/partners/{self._partner()}/merchant-integrations?tracking_id={shop_id}"
        )
        merchant = body.get("merchant_id")
        if not merchant:
            return None, False
        ready = bool(body.get("payments_receivable") and body.get("primary_email_confirmed"))
        return str(merchant), ready
