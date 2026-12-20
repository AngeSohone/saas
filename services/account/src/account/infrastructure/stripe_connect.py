"""Stripe Connect onboarding: Gnango creates the shop's own Express account, the owner finishes it on Stripe's
page (identity, bank account / IBAN: Stripe checks them, as the law requires), and card payments (Apple Pay,
Google Pay included) then settle on that account and are paid out to the owner's bank.

The platform secret key is the one an admin configured in the Stripe integration.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

import httpx
from gnango_web.errors import UpstreamError

log = logging.getLogger(__name__)
TIMEOUT = httpx.Timeout(15.0)


class StripeConnect:
    def __init__(
        self,
        secret_key: Callable[[], str | None],
        *,
        api_url: str = "https://api.stripe.com",
        client: Callable[[], httpx.Client] | None = None,
    ) -> None:
        self._key, self._api = secret_key, api_url.rstrip("/")
        self._client = client or (lambda: httpx.Client(timeout=TIMEOUT))

    def _call(
        self, method: str, path: str, data: dict[str, Any] | None = None, key: str | None = None
    ) -> Any:
        secret = self._key()
        if not secret:
            raise UpstreamError(
                "card payments are not set up on the platform yet: contact Gnango", code="PAYMENT_UNAVAILABLE"
            )
        headers = {"Authorization": f"Bearer {secret}"}
        if key:
            headers["Idempotency-Key"] = key
        try:
            with self._client() as http:
                response = http.request(method, f"{self._api}{path}", data=data, headers=headers)
        except httpx.HTTPError as e:
            log.warning("stripe unreachable: %s", e)
            raise UpstreamError("Stripe is unreachable: try again", code="PAYMENT_PROVIDER_ERROR") from e
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code >= 400 or not isinstance(body, dict):
            message = str((body.get("error") or {}).get("message") or response.status_code)[:200]
            log.warning("stripe refused %s %s: %s", method, path, message)
            raise UpstreamError("Stripe refused the request", code="PAYMENT_PROVIDER_ERROR")
        return body

    def create_account(self, *, shop_id: str, country: str, email: str | None, name: str) -> str:
        form: dict[str, Any] = {
            "type": "express",
            "country": country,
            "capabilities[card_payments][requested]": "true",
            "capabilities[transfers][requested]": "true",
            "business_profile[name]": name[:120],
            "metadata[shop_id]": shop_id,
        }
        if email:
            form["email"] = email
        body = self._call("POST", "/v1/accounts", form, key=f"gnango-account-{shop_id}")
        return str(body["id"])

    def onboarding_link(self, account_id: str, *, return_url: str, refresh_url: str) -> str:
        body = self._call(
            "POST",
            "/v1/account_links",
            {
                "account": account_id,
                "type": "account_onboarding",
                "return_url": return_url,
                "refresh_url": refresh_url,
            },
        )
        return str(body["url"])

    def is_ready(self, account_id: str) -> bool:
        """The owner finished Stripe's form and the account can take card payments."""
        body = self._call("GET", f"/v1/accounts/{account_id}")
        return bool(body.get("details_submitted") and body.get("charges_enabled"))
