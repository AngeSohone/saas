"""PayPal's webhook: the customer approved the order -> we capture it; the capture completed -> the sale is
confirmed. The browser's return to the order page confirms nothing."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from gnango_kernel.errors import NotFound

from sales.application.ports import UowFactory
from sales.domain.model import PayerInfo, Payment, PaymentMethod, PaymentStatus

log = logging.getLogger(__name__)
FAILED = frozenset({"PAYMENT.CAPTURE.DENIED", "PAYMENT.CAPTURE.DECLINED"})


@dataclass(frozen=True)
class HandlePayPalEvent:
    uow: UowFactory
    confirm: Callable[..., Any]  # ConfirmPayment
    capture: Callable[[str, str], dict[str, Any]]  # (paypal order id, merchant id) -> PayPal's order

    def __call__(self, event: dict[str, Any]) -> str:
        kind = str(event.get("event_type", ""))
        resource = event.get("resource") or {}
        if kind == "CHECKOUT.ORDER.APPROVED":
            unit = (resource.get("purchase_units") or [{}])[0]
            return self._approved(str(resource.get("id", "")), unit, resource)
        if kind == "PAYMENT.CAPTURE.COMPLETED" or kind in FAILED:
            return self._captured(kind, resource)
        return "ignored"

    def _find(self, custom_id: Any) -> tuple[Payment | None, Any]:
        try:
            shop_raw, payment_raw = str(custom_id).split(":", 1)
            shop_id, payment_id = UUID(shop_raw), UUID(payment_raw)
        except ValueError:
            return None, None
        with self.uow(shop_id) as uow:
            payment = uow.payments.get(payment_id)
            shop = uow.shops.get(shop_id)
        if payment is None or shop is None or payment.method is not PaymentMethod.PAYPAL_CHECKOUT:
            return None, None
        return payment, shop

    def _approved(self, paypal_order: str, unit: dict[str, Any], resource: dict[str, Any]) -> str:
        payment, shop = self._find(unit.get("custom_id"))
        if payment is None or not paypal_order or payment.provider_ref != paypal_order:
            return "ignored"
        merchant = shop.paypal_merchant_id
        if not merchant or (unit.get("payee") or {}).get("merchant_id") != merchant:
            log.warning(
                "paypal order %s is not payable to the merchant of shop %s", paypal_order, shop.shop_id
            )
            return "ignored"
        if payment.status is not PaymentStatus.PENDING:
            return "already"
        done = self.capture(paypal_order, merchant)
        if done.get("status") != "COMPLETED":
            return "waiting"  # the capture webhook, or a retry of this one, settles it
        return self._pay(payment, _capture_of(done), _payer(done or resource))

    def _captured(self, kind: str, capture: dict[str, Any]) -> str:
        payment, _ = self._find(capture.get("custom_id"))
        if payment is None:
            return "ignored"
        if payment.status is not PaymentStatus.PENDING:
            return "already"
        if kind in FAILED:
            return self._settle(payment, paid=False, reason="PayPal payment refused", payer=None)
        return self._pay(payment, capture, None)

    def _pay(self, payment: Payment, capture: dict[str, Any], payer: PayerInfo | None) -> str:
        amount = capture.get("amount") or {}
        expected = f"{payment.amount.to_decimal():.2f}"
        if (
            str(amount.get("value", "")) != expected
            or str(amount.get("currency_code", "")).upper() != payment.amount.currency.value
        ):
            log.error("paypal capture does not match payment %s", payment.id)
            return "ignored"
        return self._settle(payment, paid=True, reason="", payer=payer)

    def _settle(self, payment: Payment, *, paid: bool, reason: str, payer: PayerInfo | None) -> str:
        try:
            self.confirm(payment.shop_id, payment.id, paid=paid, reason=reason, payer=payer)
        except NotFound:
            return "ignored"
        return "confirmed" if paid else "failed"


def _capture_of(order: dict[str, Any]) -> dict[str, Any]:
    unit = (order.get("purchase_units") or [{}])[0]
    captures = (unit.get("payments") or {}).get("captures") or [{}]
    return captures[0] if isinstance(captures[0], dict) else {}


def _payer(order: dict[str, Any]) -> PayerInfo | None:
    payer = order.get("payer") or {}
    name = payer.get("name") or {}
    full = " ".join(p for p in (name.get("given_name"), name.get("surname")) if p)
    return PayerInfo.clean(
        name=full, email=payer.get("email_address"), country=(payer.get("address") or {}).get("country_code")
    )
