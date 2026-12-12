"""The SPI participant's notification -> the payment's outcome.

The notification is already authenticated (signature checked by the caller). Like Stripe's, it is then checked
against what Gnango created (provider id, beneficiary, amount, currency) and otherwise ignored and logged.
Every outcome is a normal return: the participant retries until it gets a 2xx.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from gnango_kernel.errors import NotFound

from sales.application.orders import ConfirmPayment
from sales.application.ports import UowFactory
from sales.domain.model import PayerInfo, PaymentMethod, PaymentStatus

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class HandleSpiNotification:
    uow: UowFactory
    confirm: ConfirmPayment
    # the participant's contract lives in infrastructure/spi.py and is injected: raw body -> normalised
    # notification (or None), and merchant reference -> (shop id, payment id)
    parse_notification: Callable[[dict[str, Any]], dict[str, Any] | None]
    parse_reference: Callable[[str], tuple[UUID, UUID] | None]

    def __call__(self, body: dict[str, Any]) -> str:
        note = self.parse_notification(body)
        ids = self.parse_reference(note["reference"]) if note else None
        if note is None or ids is None:
            return "ignored"
        shop_id, payment_id = ids
        with self.uow(shop_id) as uow:
            payment = uow.payments.get(payment_id)
            shop = uow.shops.get(shop_id)
        if payment is None or payment.method is not PaymentMethod.SPI:
            return "ignored"
        if payment.provider_ref != note["provider_ref"]:
            log.warning(
                "spi notification %s: not the request created for payment %s",
                note["provider_ref"],
                payment_id,
            )
            return "ignored"
        if not (shop and shop.spi_merchant_id and note["beneficiary"] == shop.spi_merchant_id):
            log.warning("spi notification %s: not the beneficiary of shop %s", note["provider_ref"], shop_id)
            return "ignored"
        if payment.status is not PaymentStatus.PENDING:
            return "already"
        paid = note["status"] == "paid"
        if paid and (
            note["amount"] != payment.amount.amount_minor or note["currency"] != payment.amount.currency.value
        ):
            log.error(
                "spi notification %s: amount does not match payment %s", note["provider_ref"], payment_id
            )
            return "ignored"
        try:
            payer = note.get("payer") or {}
            self.confirm(
                shop_id,
                payment_id,
                paid=paid,
                reason="mobile payment failed or expired",
                payer=PayerInfo.clean(
                    name=payer.get("name"),
                    email=payer.get("email"),
                    phone=payer.get("phone"),
                    country=payer.get("country"),
                    city=payer.get("city"),
                )
                if paid
                else None,
            )
        except NotFound:
            return "ignored"
        return "confirmed" if paid else "failed"
