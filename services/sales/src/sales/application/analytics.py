"""The shop's analysis (Business plan): sellers, monthly report, carts, customers by zone."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from uuid import UUID

from gnango_kernel.money import Currency, Money
from gnango_kernel.permissions import Actor, Permission

from sales.application.ports import SalesUnitOfWork, UowFactory
from sales.domain.model import ANALYTICS_FEATURE, FeatureNotInPlan, OrderStatus

TOP = 10
CATALOG_MAX = 500


def require_analytics(uow: SalesUnitOfWork, actor: Actor) -> Currency:
    """The analysis belongs to the Business plan (admins can switch the option on or off per shop).
    Returns the shop's currency."""
    shop = uow.shops.get(actor.shop_id)
    if shop is None or ANALYTICS_FEATURE not in shop.features:
        raise FeatureNotInPlan("the analysis is part of the Business plan", feature=ANALYTICS_FEATURE)
    return shop.currency or Currency.XOF


@dataclass(frozen=True)
class ProductFigure:
    product_id: UUID | None
    name: str
    image: str | None
    units: int
    revenue: Money


@dataclass(frozen=True)
class DayRevenue:
    day: date
    revenue: Money
    orders: int


@dataclass(frozen=True)
class Analytics:
    start: datetime
    end: datetime
    currency: Currency
    revenue: Money  # money received in the period, VAT included
    vat: Money
    orders: int
    average_basket: Money
    previous_revenue: Money  # the same length of time just before: to show the trend
    days: list[DayRevenue] = field(default_factory=list)
    top: list[ProductFigure] = field(default_factory=list)
    flop: list[ProductFigure] = field(default_factory=list)


@dataclass(frozen=True)
class GetAnalytics:
    uow: UowFactory

    def __call__(self, actor: Actor, *, start: datetime, end: datetime) -> Analytics:
        actor.require(Permission.SALES_READ)
        with self.uow(actor.shop_id) as uow:
            currency = require_analytics(uow, actor)
            sales = [s for s in uow.sales.between(start - (end - start), end) if s.total.currency == currency]
            catalogue = uow.products.on_sale(actor.shop_id, CATALOG_MAX)
        current = [s for s in sales if s.paid_at >= start]
        zero = Money.zero(currency)
        revenue = sum((s.total for s in current), zero)
        vat = sum((s.tax for s in current), zero)
        previous = sum((s.total for s in sales if s.paid_at < start), zero)

        per_day: dict[date, list[Money]] = defaultdict(list)
        units: dict[UUID | None, int] = defaultdict(int)
        money: dict[UUID | None, Money] = defaultdict(lambda: zero)
        names: dict[UUID | None, tuple[str, str | None]] = {}
        for s in current:
            per_day[s.paid_at.date()].append(s.total)
            for line in s.lines:
                units[line.product_id] += line.quantity
                money[line.product_id] = money[line.product_id] + line.total
                names.setdefault(line.product_id, (line.label, line.image))
        known = {p.product_id: p for p in catalogue}
        for pid in list(names):
            if pid in known:  # the product's own name, not "Wax (Rouge / M)"
                names[pid] = (known[pid].name, known[pid].images[0] if known[pid].images else names[pid][1])

        def figure(pid: UUID | None) -> ProductFigure:
            if pid in names:
                name, image = names[pid]
            else:  # on sale but never sold in the period
                ref = known[pid] if pid is not None else None
                name, image = (ref.name if ref else "", ref.images[0] if ref and ref.images else None)
            return ProductFigure(pid, name, image, units.get(pid, 0), money.get(pid, zero))

        sold = sorted(units, key=lambda p: (-money[p].amount_minor, -units[p]))
        top = [figure(p) for p in sold[:TOP]]
        # the worst: products on sale that sold least in the period (unsold ones first)
        pool = {*known, *(p for p in units if p is not None)}
        ranking = sorted(pool, key=lambda p: (units.get(p, 0), money.get(p, zero).amount_minor, str(p)))
        flop = [figure(p) for p in ranking[:TOP]]
        days = [DayRevenue(d, sum(totals, zero), len(totals)) for d, totals in sorted(per_day.items())]
        average = Money(revenue.amount_minor // len(current), currency) if current else zero
        return Analytics(start, end, currency, revenue, vat, len(current), average, previous, days, top, flop)


# --- monthly report -------------------------------------------------------------------------------------
ABANDONED = frozenset({OrderStatus.EXPIRED, OrderStatus.CANCELLED, OrderStatus.OUT_OF_STOCK})
ZONES_MAX = 50
CUSTOMERS_TOP = 10
UNKNOWN = ""  # a customer without country or city


def _month(d: datetime | date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def _first_of(year: int, month: int) -> date:
    return date(year + (month - 1) // 12, (month - 1) % 12 + 1, 1)


def window(today: date, months: int) -> tuple[date, date]:
    """From the first day of the month `months - 1` back to the first day after this month."""
    first = _first_of(today.year, today.month - (months - 1))
    return first, _first_of(today.year, today.month + 1)


@dataclass(frozen=True)
class MonthFigures:
    month: str  # YYYY-MM
    revenue: Money  # received, VAT included
    vat: Money
    net_revenue: Money  # without VAT
    orders: int  # paid orders and shop sales
    charges: Money  # entered by the owner (rent, salaries…)
    carts: int  # online carts started (orders placed by customers)
    carts_paid: int
    carts_abandoned: int  # expired, cancelled or refused for lack of stock
    abandoned_value: Money  # what those carts were worth
    average_cart: Money  # of every cart started
    conversion: float  # paid carts / carts started (0..1)


@dataclass(frozen=True)
class MonthlyReport:
    currency: Currency
    months: list[MonthFigures] = field(default_factory=list)  # oldest first, every month of the window


@dataclass(frozen=True)
class GetMonthlyReport:
    uow: UowFactory

    def __call__(self, actor: Actor, *, today: date, months: int) -> MonthlyReport:
        actor.require(Permission.COST_READ)  # profit and charges: the owner's eyes only
        first, after = window(today, max(1, min(months, 24)))
        start = datetime.combine(first, datetime.min.time(), tzinfo=UTC)
        end = datetime.combine(after, datetime.min.time(), tzinfo=UTC)
        with self.uow(actor.shop_id) as uow:
            currency = require_analytics(uow, actor)
            sales = [s for s in uow.sales.between(start, end) if s.total.currency == currency]
            carts = [o for o in uow.orders.created_between(start, end) if o.currency == currency]
            expenses = [e for e in uow.expenses.between(first, after) if e.amount.currency == currency]
        zero = Money.zero(currency)
        keys, cursor = [], first
        while cursor < after:
            keys.append(_month(cursor))
            cursor = _first_of(cursor.year, cursor.month + 1)
        by_sales: dict[str, list] = defaultdict(list)
        for s in sales:
            by_sales[_month(s.paid_at)].append(s)
        by_carts: dict[str, list] = defaultdict(list)
        for o in carts:
            by_carts[_month(o.created_at)].append(o)
        by_charges: dict[str, Money] = defaultdict(lambda: zero)
        for e in expenses:
            by_charges[_month(e.spent_on)] = by_charges[_month(e.spent_on)] + e.amount
        out: list[MonthFigures] = []
        for key in keys:
            made = by_sales.get(key, [])
            revenue = sum((s.total for s in made), zero)
            vat = sum((s.tax for s in made), zero)
            started = by_carts.get(key, [])
            paid = [o for o in started if o.status is OrderStatus.PAID]
            lost = [o for o in started if o.status in ABANDONED]
            lost_value = sum((o.total for o in lost), zero)
            value = sum((o.total for o in started), zero)
            out.append(
                MonthFigures(
                    month=key,
                    revenue=revenue,
                    vat=vat,
                    net_revenue=revenue - vat,
                    orders=len(made),
                    charges=by_charges.get(key, zero),
                    carts=len(started),
                    carts_paid=len(paid),
                    carts_abandoned=len(lost),
                    abandoned_value=lost_value,
                    average_cart=Money(value.amount_minor // len(started), currency) if started else zero,
                    conversion=len(paid) / len(started) if started else 0.0,
                )
            )
        return MonthlyReport(currency, out)


# --- customers by zone ----------------------------------------------------------------------------------
@dataclass(frozen=True)
class ZoneFigure:
    country: str  # ISO 3166-1 alpha-2, "" when unknown
    city: str  # "" when unknown or when the figure is the country's total
    customers: int
    orders: int
    spent: Money


@dataclass(frozen=True)
class CustomerFigure:
    customer_id: UUID
    name: str
    country: str
    city: str
    orders: int
    spent: Money


@dataclass(frozen=True)
class CustomerZones:
    start: datetime
    end: datetime
    currency: Currency
    countries: list[ZoneFigure] = field(default_factory=list)  # by amount spent
    cities: list[ZoneFigure] = field(default_factory=list)
    top_customers: list[CustomerFigure] = field(default_factory=list)


@dataclass(frozen=True)
class GetCustomerZones:
    uow: UowFactory

    def __call__(self, actor: Actor, *, start: datetime, end: datetime) -> CustomerZones:
        actor.require(Permission.SALES_READ)
        actor.require(Permission.CUSTOMERS_READ)
        with self.uow(actor.shop_id) as uow:
            currency = require_analytics(uow, actor)
            sales = [s for s in uow.sales.between(start, end) if s.total.currency == currency]
            known = {c.id: c for c in uow.customers.by_ids(list({s.buyer.customer_id for s in sales}))}
        zero = Money.zero(currency)
        spent: dict[UUID, Money] = defaultdict(lambda: zero)
        orders: dict[UUID, int] = defaultdict(int)
        for s in sales:
            spent[s.buyer.customer_id] = spent[s.buyer.customer_id] + s.total
            orders[s.buyer.customer_id] += 1

        def place(cid: UUID) -> tuple[str, str]:
            c = known.get(cid)
            return (
                ((c.country or UNKNOWN).upper(), (c.city or UNKNOWN).strip().title())
                if c
                else (UNKNOWN, UNKNOWN)
            )

        by_country: dict[str, list[UUID]] = defaultdict(list)
        by_city: dict[tuple[str, str], list[UUID]] = defaultdict(list)
        for cid in spent:
            country, city = place(cid)
            by_country[country].append(cid)
            by_city[(country, city)].append(cid)

        def figure(country: str, city: str, ids: list[UUID]) -> ZoneFigure:
            return ZoneFigure(
                country, city, len(ids), sum(orders[i] for i in ids), sum((spent[i] for i in ids), zero)
            )

        countries = sorted(
            (figure(c, UNKNOWN, ids) for c, ids in by_country.items()), key=lambda z: -z.spent.amount_minor
        )
        cities = sorted(
            (figure(c, city, ids) for (c, city), ids in by_city.items()), key=lambda z: -z.spent.amount_minor
        )[:ZONES_MAX]
        best = sorted(spent, key=lambda i: -spent[i].amount_minor)[:CUSTOMERS_TOP]
        top = [
            CustomerFigure(i, known[i].name if i in known else "", *place(i), orders[i], spent[i])
            for i in best
        ]
        return CustomerZones(start, end, currency, countries, cities, top)
