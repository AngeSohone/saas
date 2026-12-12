"""BCEAO SPI (UEMOA instant payments) through the shop's platform participant.

!!! PLACEHOLDER CONTRACT !!!
Gnango reaches the SPI through a participant (a bank or payment institution) whose API is not public and
differs from one participant to the next. This file defines the contract Gnango needs, with a plausible REST
shape, and is **the only place that knows it**. When the participant's documentation is available, adapt
`_request_body`, `_parse_created`, `parse_notification` and the signature scheme in `verify_signature`;
nothing else changes. All addresses and secrets come from the settings (`SPI_*`), never from code.

The flow:

1. `start`: a payment request is created at the participant for the shop's beneficiary account. It answers
   with its own id, a payment page (`payment_url`) and the `qr_payload` that a wallet scans.
2. The customer pays with their mobile wallet (opening `payment_url`) or scans the QR code.
3. The participant calls Gnango's webhook (`/public/webhooks/spi`) with a signed notification; only then is
   the payment confirmed (`application/spi_events.py`).
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import time
from collections.abc import Callable
from typing import Any
from uuid import UUID

import httpx
from gnango_web.errors import UpstreamError

from sales.application.ports import Checkout
from sales.domain.model import Order, Payment, PaymentMethod, ShopProfile

log = logging.getLogger(__name__)
TIMEOUT = httpx.Timeout(15.0)
SIGNATURE_HEADER = "x-spi-signature"  # placeholder: the participant's header name


def reference_of(payment: Payment) -> str:
    """The merchant reference sent to the participant: shop and payment ids, so a notification alone is enough
    to find the payment (64 hex characters)."""
    return f"{payment.shop_id.hex}{payment.id.hex}"


def parse_reference(reference: str) -> tuple[UUID, UUID] | None:
    try:
        return UUID(hex=reference[:32]), UUID(hex=reference[32:])
    except ValueError:
        return None


class SpiGateway:
    def __init__(
        self,
        *,
        api_url: str,
        token_url: str,
        client_id: str,
        client_secret: str,
        participant_code: str,
        ttl_seconds: int = 1200,
        client: Callable[[], httpx.Client] | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._api, self._token_url = api_url.rstrip("/"), token_url
        self._id, self._secret, self._participant = client_id, client_secret, participant_code
        self._ttl = ttl_seconds
        self._client = client or (lambda: httpx.Client(timeout=TIMEOUT))
        self._clock = clock
        self._token: tuple[str, float] | None = None

    def available(self, method: PaymentMethod) -> bool:
        return method is PaymentMethod.SPI

    def start(self, payment: Payment, order: Order, shop: ShopProfile) -> Checkout:
        if not shop.spi_merchant_id:
            raise UpstreamError("this shop's SPI account is not known yet", code="PAYMENT_UNAVAILABLE")
        try:
            with self._client() as http:
                response = http.post(
                    f"{self._api}/payment-requests",
                    json=self._request_body(payment, order, shop),
                    headers={
                        "Authorization": f"Bearer {self._access_token(http)}",
                        "Idempotency-Key": f"spi-{payment.id}",
                    },
                )
        except httpx.HTTPError as e:
            log.warning("spi participant unreachable for payment %s: %s", payment.id, e)
            raise UpstreamError(
                "the mobile payment service is unreachable: try again", code="PAYMENT_PROVIDER_ERROR"
            ) from e
        body = _json(response)
        created = None if response.status_code >= 400 else self._parse_created(body)
        if created is None:
            log.warning("spi participant refused payment %s: HTTP %s", payment.id, response.status_code)
            raise UpstreamError(
                "the mobile payment service refused this payment", code="PAYMENT_PROVIDER_ERROR"
            )
        return created

    # -- the participant's contract (placeholder) -----------------------------------------------------------
    def _request_body(self, payment: Payment, order: Order, shop: ShopProfile) -> dict[str, Any]:
        return {
            "participant_code": self._participant,
            "reference": reference_of(payment),
            "beneficiary": shop.spi_merchant_id,
            "amount": payment.amount.amount_minor,  # XOF has no minor unit
            "currency": payment.amount.currency.value,
            "description": f"{shop.name} · {order.number}"[:140],
            "expires_in": self._ttl,
        }

    @staticmethod
    def _parse_created(body: dict[str, Any]) -> Checkout | None:
        if not body.get("id") or not body.get("payment_url"):
            return None
        return Checkout(
            provider_ref=str(body["id"]),
            checkout_url=str(body["payment_url"]),
            qr_payload=str(body["qr_payload"]) if body.get("qr_payload") else None,
        )

    # -- OAuth2 client credentials (placeholder) ------------------------------------------------------------
    def _access_token(self, http: httpx.Client) -> str:
        now = self._clock()
        if self._token and self._token[1] > now + 30:
            return self._token[0]
        response = http.post(
            self._token_url,
            data={"grant_type": "client_credentials", "client_id": self._id, "client_secret": self._secret},
        )
        body = _json(response)
        if response.status_code >= 400 or not body.get("access_token"):
            raise httpx.HTTPError(f"token endpoint answered HTTP {response.status_code}")
        self._token = (str(body["access_token"]), now + float(body.get("expires_in") or 300))
        return self._token[0]


def _json(response: httpx.Response) -> dict[str, Any]:
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


# -- the participant's notification (placeholder) ------------------------------------------------------------
def verify_signature(payload: bytes, signature: str, secret: str) -> bool:
    """Placeholder scheme: hex HMAC-SHA256 of the raw body, keyed with the webhook secret."""
    expected = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return bool(signature) and hmac.compare_digest(expected, signature.strip().lower())


def parse_notification(body: dict[str, Any]) -> dict[str, Any] | None:
    """Normalise the participant's notification to
    `{provider_ref, reference, status: paid|failed, amount, currency, beneficiary, payer}`
    (`payer`: `{name, email, phone, country, city}` as the participant gives it, possibly empty), or None
    when it is not a final answer about a payment request. Adapt the field names here."""
    status = {"paid": "paid", "failed": "failed", "expired": "failed", "rejected": "failed"}.get(
        str(body.get("status", "")).lower()
    )
    if status is None or not body.get("id") or not body.get("reference"):
        return None
    return {
        "provider_ref": str(body["id"]),
        "reference": str(body["reference"]),
        "status": status,
        "amount": body.get("amount"),
        "currency": str(body.get("currency", "")).upper(),
        "beneficiary": body.get("beneficiary"),
        "payer": body.get("payer") if isinstance(body.get("payer"), dict) else {},
    }
