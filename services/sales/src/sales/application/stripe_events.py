"""Stripe's webhook -> the payment's outcome.

The event is already authenticated (signature checked by the caller). It is then checked against what
Gnango created: the session must be the one stored on the payment, for the same amount and currency, on the
shop's own connected account. Anything else is ignored (and logged) rather than trusted. Stripe retries
until it gets a 2xx, so every outcome here, including "ignored", is a normal return.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from gnango_kernel.errors import NotFound

from sales.application.orders import ConfirmPayment
from sales.application.ports import UowFactory
from sales.domain.model import PayerInfo, PaymentMethod, PaymentStatus

log = logging.getLogger(__name__)

PAID = {"checkout.session.completed", "checkout.session.async_payment_succeeded"}
FAILED = {"checkout.session.async_payment_failed", "checkout.session.expired"}


@dataclass(frozen=True)
class HandleStripeEvent:
    uow: UowFactory
    confirm: ConfirmPayment

    def __call__(self, event: dict[str, Any]) -> str:
        kind = str(event.get("type", ""))
        if kind not in PAID | FAILED:
            return "ignored"
        session = (event.get("data") or {}).get("object") or {}
        try:
            payment_id = UUID(str((session.get("metadata") or {})["payment_id"]))
            shop_id = UUID(str(session["metadata"]["shop_id"]))
        except (KeyError, ValueError):
            log.warning("stripe event %s without our metadata", event.get("id"))
            return "ignored"
        with self.uow(shop_id) as uow:
            payment = uow.payments.get(payment_id)
            shop = uow.shops.get(shop_id)
        if payment is None or payment.method is not PaymentMethod.CARD:
            return "ignored"
        if payment.provider_ref != session.get("id"):
            log.warning("stripe event %s: session is not the one of payment %s", event.get("id"), payment_id)
            return "ignored"
        account = event.get("account")
        if not (shop and shop.stripe_account_id and account == shop.stripe_account_id):
            log.warning(
                "stripe event %s: not from the connected account of shop %s", event.get("id"), shop_id
            )
            return "ignored"
        if payment.status is not PaymentStatus.PENDING:
            return "already"
        if kind in PAID:
            if session.get("payment_status") != "paid":
                return "waiting"  # an asynchronous method: the final event comes later
            if (
                session.get("amount_total") != payment.amount.amount_minor
                or str(session.get("currency", "")).upper() != payment.amount.currency.value
            ):
                log.error("stripe event %s: amount does not match payment %s", event.get("id"), payment_id)
                return "ignored"
        try:
            self.confirm(
                shop_id,
                payment_id,
                paid=kind in PAID,
                reason=_reason(kind),
                payer=_payer(session) if kind in PAID else None,
            )
        except NotFound:
            return "ignored"
        return "confirmed" if kind in PAID else "failed"


def _payer(session: dict[str, Any]) -> PayerInfo:
    """Who paid, as Checkout collected it (`customer_details`): name, email, phone, billing address."""
    details = session.get("customer_details") or {}
    address = details.get("address") or {}
    return PayerInfo.clean(
        name=details.get("name"),
        email=details.get("email"),
        phone=details.get("phone"),
        country=address.get("country"),
        city=address.get("city"),
    )


def _reason(kind: str) -> str:
    return "checkout expired" if kind == "checkout.session.expired" else "card payment failed"
