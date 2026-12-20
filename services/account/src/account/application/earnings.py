"""What Gnango earned from the shops' subscriptions, per country: the figures a tax institution asks for.

Only money actually received counts (paid payments, dated by `paid_at`), whatever the way it came in: online,
or recorded by an admin (cash, transfer, mobile money). Amounts include VAT; the VAT is the part of the gross
that belongs to the country's standard rate, so `gross = net + vat`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_EVEN, Decimal
from uuid import UUID

from gnango_kernel.markets import country_profile
from gnango_kernel.money import Currency

from account.application.integrations import Operator
from account.application.ports import UowFactory


@dataclass(frozen=True)
class EarningLine:
    paid_at: datetime
    shop_id: UUID
    shop_name: str
    country: str
    currency: Currency
    plan: str
    months: int
    method: str
    reference: str | None
    gross: int
    vat: int
    net: int


@dataclass
class CountryTotal:
    country: str
    currency: Currency
    vat_rate: Decimal
    payments: int = 0
    gross: int = 0
    vat: int = 0
    net: int = 0


@dataclass(frozen=True)
class EarningsReport:
    start: datetime
    end: datetime
    totals: list[CountryTotal]
    lines: list[EarningLine]


def split_vat(gross: int, rate: Decimal) -> tuple[int, int]:
    """(vat, net) of a VAT-inclusive amount in minor units."""
    if rate <= 0:
        return 0, gross
    vat = int((Decimal(gross) * rate / (Decimal(100) + rate)).quantize(Decimal(1), rounding=ROUND_HALF_EVEN))
    return vat, gross - vat


@dataclass(frozen=True)
class GetEarnings:
    uow: UowFactory

    def __call__(
        self, operator: Operator, *, start: datetime, end: datetime, country: str | None = None
    ) -> EarningsReport:
        operator.require_admin()
        with self.uow(system=True) as uow:
            payments = uow.payments.paid_between(start, end)
            shops = {s.id: s for s in uow.shops.all()}
        wanted = (country or "").strip().upper() or None
        lines: list[EarningLine] = []
        totals: dict[tuple[str, Currency], CountryTotal] = {}
        for p in payments:
            shop = shops.get(p.shop_id)
            if shop is None or (wanted and shop.country.upper() != wanted):
                continue
            rate = country_profile(shop.country).tax_rate
            vat, net = split_vat(p.amount.amount_minor, rate)
            assert p.paid_at is not None
            lines.append(
                EarningLine(
                    p.paid_at, shop.id, shop.name, shop.country.upper(), p.amount.currency, p.plan.value,
                    p.months, p.method.value, p.reference, p.amount.amount_minor, vat, net,
                )
            )  # fmt: skip
            total = totals.setdefault(
                (shop.country.upper(), p.amount.currency),
                CountryTotal(shop.country.upper(), p.amount.currency, rate),
            )
            total.payments += 1
            total.gross += p.amount.amount_minor
            total.vat += vat
            total.net += net
        ordered = sorted(totals.values(), key=lambda t: (t.country, t.currency.value))
        return EarningsReport(start, end, ordered, lines)
