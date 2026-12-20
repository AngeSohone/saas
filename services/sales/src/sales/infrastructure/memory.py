"""In-memory unit of work for unit/API tests and local runs without PostgreSQL. A system unit of work
(no shop) sees every shop, like the SQL one bypassing row-level security."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any
from uuid import UUID

from gnango_db.uow import InMemoryUnitOfWork, TrackingRepository
from gnango_kernel.errors import VersionConflict

from sales.domain.model import (
    OPEN_STATUSES,
    CategoryRef,
    Channel,
    Customer,
    Expense,
    Order,
    OrderStatus,
    Payment,
    PaymentStatus,
    ProductRef,
    Review,
    ReviewSummary,
    Sale,
    ShopProfile,
)


@dataclass
class _Store:
    shops: dict[UUID, ShopProfile] = field(default_factory=dict)
    products: dict[UUID, ProductRef] = field(default_factory=dict)
    categories: dict[UUID, CategoryRef] = field(default_factory=dict)
    availability: dict[tuple[UUID, UUID], tuple[UUID, int, int]] = field(default_factory=dict)
    customers: dict[UUID, Customer] = field(default_factory=dict)
    orders: dict[UUID, Order] = field(default_factory=dict)
    payments: dict[UUID, Payment] = field(default_factory=dict)
    sales: dict[UUID, Sale] = field(default_factory=dict)
    reviews: dict[UUID, Review] = field(default_factory=dict)
    expenses: dict[UUID, Expense] = field(default_factory=dict)
    counters: dict[tuple[UUID, str], int] = field(default_factory=dict)


class _Scoped(TrackingRepository):
    def __init__(self, store: _Store, shop_id: UUID | None) -> None:
        super().__init__()
        self._st, self._shop = store, shop_id

    def _mine(self, items: dict[UUID, Any]) -> list[Any]:
        return [x for x in items.values() if self._shop is None or x.shop_id == self._shop]

    def _one(self, items: dict[UUID, Any], key: UUID) -> Any:
        x = items.get(key)
        return (
            self._track(copy.deepcopy(x)) if x and (self._shop is None or x.shop_id == self._shop) else None
        )

    def _put(self, items: dict[UUID, Any], x: Any, *, check: bool) -> None:
        if check:
            stored = items.get(x.id)
            if stored is None or stored.version != x.version:
                raise VersionConflict("modified by someone else")
            x.version += 1
        items[x.id] = copy.deepcopy(x)
        self._track(x)


def _page(items: list[Any], after: UUID | None, limit: int) -> list[Any]:
    ordered = sorted(items, key=lambda x: x.id, reverse=True)
    if after:
        ordered = [x for x in ordered if x.id < after]
    return [copy.deepcopy(x) for x in ordered[:limit]]


class MemShops:
    def __init__(self, store: _Store) -> None:
        self._st = store

    def lock(self, shop_id: UUID) -> ShopProfile:
        return copy.deepcopy(self._st.shops.setdefault(shop_id, ShopProfile(shop_id)))

    def get(self, shop_id: UUID) -> ShopProfile | None:
        return copy.deepcopy(self._st.shops.get(shop_id))

    def by_slug(self, slug: str) -> ShopProfile | None:
        found = next((s for s in self._st.shops.values() if s.slug == slug), None)
        return copy.deepcopy(found)

    def save(self, shop: ShopProfile) -> None:
        self._st.shops[shop.shop_id] = copy.deepcopy(shop)


class MemProducts:
    def __init__(self, store: _Store) -> None:
        self._st = store

    def get(self, product_id: UUID, *, lock: bool = False) -> ProductRef | None:
        return copy.deepcopy(self._st.products.get(product_id))

    def by_variant(self, variant_id: UUID) -> ProductRef | None:
        found = next((p for p in self._st.products.values() if variant_id in p.variants), None)
        return copy.deepcopy(found)

    def upsert(self, product: ProductRef) -> None:
        self._st.products[product.product_id] = copy.deepcopy(product)

    def on_sale(self, shop_id: UUID, limit: int) -> list[ProductRef]:
        found = [
            p
            for p in self._st.products.values()
            if p.shop_id == shop_id and p.active and p.published and p.variants
        ]
        return copy.deepcopy(sorted(found, key=lambda p: p.name.lower())[:limit])


class MemCategories:
    def __init__(self, store: _Store) -> None:
        self._st = store

    def get(self, category_id: UUID) -> CategoryRef | None:
        return copy.deepcopy(self._st.categories.get(category_id))

    def upsert(self, category: CategoryRef) -> None:
        self._st.categories[category.category_id] = copy.deepcopy(category)

    def for_shop(self, shop_id: UUID) -> list[CategoryRef]:
        return copy.deepcopy([c for c in self._st.categories.values() if c.shop_id == shop_id])


class MemAvailability:
    def __init__(self, store: _Store, shop_id: UUID | None) -> None:
        self._st, self._shop = store, shop_id

    def set(self, variant_id: UUID, location_id: UUID, available: int, version: int) -> None:
        known = self._st.availability.get((variant_id, location_id))
        if known and version and known[2] > version:
            return
        assert self._shop is not None
        self._st.availability[(variant_id, location_id)] = (self._shop, available, version)

    def available(self, variant_ids: list[UUID]) -> dict[UUID, int]:
        out: dict[UUID, int] = {}
        for (variant_id, _), (_, available, _) in self._st.availability.items():
            if variant_id in variant_ids:
                out[variant_id] = out.get(variant_id, 0) + available
        return out


class MemCustomers(_Scoped):
    def get(self, customer_id: UUID, *, for_update: bool = False) -> Customer | None:
        return self._one(self._st.customers, customer_id)

    def by_phone(self, phone: str, *, for_update: bool = False) -> Customer | None:
        found = next((c for c in self._mine(self._st.customers) if c.phone == phone), None)
        return self._track(copy.deepcopy(found)) if found else None

    def same_person(self, phone: str) -> list[Customer]:
        return [copy.deepcopy(c) for c in self._mine(self._st.customers) if c.phone == phone]

    def by_ids(self, ids: list[UUID]) -> list[Customer]:
        wanted = set(ids)
        return [copy.deepcopy(c) for c in self._mine(self._st.customers) if c.id in wanted]

    def with_whatsapp_consent(self, *, limit: int) -> list[Customer]:
        found = [c for c in self._mine(self._st.customers) if c.whatsapp_consent.value == "granted"]
        return [copy.deepcopy(c) for c in sorted(found, key=lambda c: c.id, reverse=True)[:limit]]

    def by_email(self, email: str) -> Customer | None:
        found = next((c for c in self._mine(self._st.customers) if c.email == email.lower()), None)
        return self._track(copy.deepcopy(found)) if found else None

    def add(self, customer: Customer) -> None:
        self._put(self._st.customers, customer, check=False)

    def save(self, customer: Customer) -> None:
        self._put(self._st.customers, customer, check=True)

    def search(self, *, q: str | None, after: UUID | None, limit: int) -> list[Customer]:
        items = self._mine(self._st.customers)
        if q:
            needle = q.lower()
            items = [
                c
                for c in items
                if needle in c.name.lower()
                or needle in c.phone
                or any(needle in h.lower() for h in c.socials.values())
            ]
        return _page(items, after, limit)


class MemReviews:
    def __init__(self, store: _Store, shop_id: UUID | None) -> None:
        self._st, self._shop = store, shop_id

    def _mine(self) -> list[Review]:
        return [r for r in self._st.reviews.values() if self._shop is None or r.shop_id == self._shop]

    def get(self, review_id: UUID) -> Review | None:
        return next((copy.deepcopy(r) for r in self._mine() if r.id == review_id), None)

    def for_order_product(self, order_id: UUID, product_id: UUID) -> Review | None:
        found = next((r for r in self._mine() if r.order_id == order_id and r.product_id == product_id), None)
        return copy.deepcopy(found)

    def for_order(self, order_id: UUID) -> list[Review]:
        return [copy.deepcopy(r) for r in self._mine() if r.order_id == order_id]

    def upsert(self, review: Review) -> None:
        self._st.reviews[review.id] = copy.deepcopy(review)

    def for_product(self, product_id: UUID, *, visible_only: bool, limit: int) -> list[Review]:
        found = [r for r in self._mine() if r.product_id == product_id and not (visible_only and r.hidden)]
        return copy.deepcopy(sorted(found, key=lambda r: r.created_at, reverse=True)[:limit])

    def recent(self, *, limit: int) -> list[Review]:
        return copy.deepcopy(sorted(self._mine(), key=lambda r: r.created_at, reverse=True)[:limit])

    def summaries(self, product_ids: list[UUID]) -> dict[UUID, ReviewSummary]:
        out: dict[UUID, ReviewSummary] = {}
        for pid in product_ids:
            ratings = [r.rating for r in self._mine() if r.product_id == pid and not r.hidden]
            if ratings:
                out[pid] = ReviewSummary(len(ratings), round(sum(ratings) / len(ratings), 1))
        return out


class MemOrders(_Scoped):
    def get(self, order_id: UUID, *, for_update: bool = False) -> Order | None:
        return self._one(self._st.orders, order_id)

    def by_token(self, token: str) -> Order | None:
        found = next((o for o in self._mine(self._st.orders) if o.token == token), None)
        return self._track(copy.deepcopy(found)) if found else None

    def by_courier_token(self, token: str) -> Order | None:
        found = next((o for o in self._mine(self._st.orders) if o.courier_token == token), None)
        return self._track(copy.deepcopy(found)) if found else None

    def add(self, order: Order) -> None:
        self._put(self._st.orders, order, check=False)

    def save(self, order: Order) -> None:
        self._put(self._st.orders, order, check=True)

    def search(
        self,
        *,
        status: OrderStatus | None,
        channel: Channel | None,
        customer_id: UUID | None,
        after: UUID | None,
        limit: int,
    ) -> list[Order]:
        items = [
            o
            for o in self._mine(self._st.orders)
            if (status is None or o.status is status)
            and (channel is None or o.channel is channel)
            and (customer_id is None or o.buyer.customer_id == customer_id)
        ]
        return _page(items, after, limit)

    def due_for_review(self, before: datetime, limit: int) -> list[Order]:
        due = [
            o
            for o in self._mine(self._st.orders)
            if o.status is OrderStatus.PAID
            and o.review_invited_at is None
            and (o.delivered_at or o.shipped_at or o.paid_at or before) <= before
        ]
        key = lambda o: o.delivered_at or o.shipped_at or o.paid_at or before  # noqa: E731
        return [copy.deepcopy(o) for o in sorted(due, key=key)][:limit]

    def created_between(self, start: datetime, end: datetime) -> list[Order]:
        found = [o for o in self._mine(self._st.orders) if start <= o.created_at < end]
        return [copy.deepcopy(o) for o in sorted(found, key=lambda o: o.created_at)]

    def overdue(self, now: datetime, limit: int) -> list[Order]:
        due = [
            o
            for o in self._mine(self._st.orders)
            if o.status in OPEN_STATUSES and o.expires_at is not None and o.expires_at <= now
        ]
        return [copy.deepcopy(o) for o in sorted(due, key=lambda o: o.expires_at or now)][:limit]


class MemPayments(_Scoped):
    def get(self, payment_id: UUID, *, for_update: bool = False) -> Payment | None:
        return self._one(self._st.payments, payment_id)

    def for_order(self, order_id: UUID) -> list[Payment]:
        found = [p for p in self._mine(self._st.payments) if p.order_id == order_id]
        return [self._track(copy.deepcopy(p)) for p in sorted(found, key=lambda p: p.id)]

    def add(self, payment: Payment) -> None:
        self._put(self._st.payments, payment, check=False)

    def save(self, payment: Payment) -> None:
        self._put(self._st.payments, payment, check=True)

    def search(self, *, status: PaymentStatus | None, after: UUID | None, limit: int) -> list[Payment]:
        items = [p for p in self._mine(self._st.payments) if status is None or p.status is status]
        return _page(items, after, limit)


class MemSales(_Scoped):
    def get(self, sale_id: UUID) -> Sale | None:
        return self._one(self._st.sales, sale_id)

    def for_order(self, order_id: UUID) -> Sale | None:
        found = next((s for s in self._mine(self._st.sales) if s.order_id == order_id), None)
        return copy.deepcopy(found)

    def by_token(self, token: str) -> Sale | None:
        found = next((s for s in self._mine(self._st.sales) if s.token == token), None)
        return copy.deepcopy(found)

    def add(self, sale: Sale) -> None:
        self._put(self._st.sales, sale, check=False)

    def search(
        self, *, channel: Channel | None, customer_id: UUID | None, after: UUID | None, limit: int
    ) -> list[Sale]:
        items = [
            s
            for s in self._mine(self._st.sales)
            if (channel is None or s.channel is channel)
            and (customer_id is None or s.buyer.customer_id == customer_id)
        ]
        return _page(items, after, limit)

    def between(self, start: datetime, end: datetime) -> list[Sale]:
        return [copy.deepcopy(s) for s in self._mine(self._st.sales) if start <= s.paid_at < end]


class MemExpenses:
    def __init__(self, store: _Store, shop_id: UUID | None) -> None:
        self._st, self._shop = store, shop_id

    def get(self, expense_id: UUID) -> Expense | None:
        found = self._st.expenses.get(expense_id)
        ok = found and (self._shop is None or found.shop_id == self._shop)
        return copy.deepcopy(found) if ok else None

    def add(self, expense: Expense) -> None:
        self._st.expenses[expense.id] = copy.deepcopy(expense)

    def delete(self, expense_id: UUID) -> None:
        self._st.expenses.pop(expense_id, None)

    def between(self, start: date, end: date) -> list[Expense]:
        mine = [
            e
            for e in self._st.expenses.values()
            if (self._shop is None or e.shop_id == self._shop) and start <= e.spent_on < end
        ]
        return copy.deepcopy(sorted(mine, key=lambda e: e.spent_on, reverse=True))


class MemCounters:
    def __init__(self, store: _Store) -> None:
        self._st = store

    def next(self, shop_id: UUID, key: str) -> int:
        n = self._st.counters.get((shop_id, key), 0) + 1
        self._st.counters[(shop_id, key)] = n
        return n


class InMemorySalesUow(InMemoryUnitOfWork):
    """Shared by every call (like a database); `uow(shop_id)` scopes the repositories to the shop."""

    def __init__(self, store: _Store | None = None, shop_id: UUID | None = None, root: Any = None) -> None:
        super().__init__()
        self._store = store or _Store()
        self._shop = shop_id
        self._root = root or self

    def __call__(self, shop_id: UUID | None = None, *, system: bool = False) -> InMemorySalesUow:
        return InMemorySalesUow(self._store, None if system else shop_id, self._root)

    def _repositories(self) -> list[TrackingRepository]:
        st, shop = self._store, self._shop
        self.shops, self.products, self.counters = MemShops(st), MemProducts(st), MemCounters(st)
        self.categories = MemCategories(st)
        self.availability = MemAvailability(st, shop)
        self.customers, self.orders = MemCustomers(st, shop), MemOrders(st, shop)
        self.payments, self.sales = MemPayments(st, shop), MemSales(st, shop)
        self.reviews = MemReviews(st, shop)
        self.expenses = MemExpenses(st, shop)
        return [self.customers, self.orders, self.payments, self.sales]

    def commit(self) -> None:
        root = self._root
        if root is not self:  # one event log and inbox for the whole store
            events = self._collect()
            root.published.extend(events)
            root._inbox |= self._pending_inbox
            root.commits += 1
            self._pending_inbox = set()
            return
        super().commit()

    def inbox_seen(self, message_id: str, consumer: str) -> bool:
        return (message_id, consumer) in self._root._inbox
