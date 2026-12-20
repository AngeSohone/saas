from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol, Self
from uuid import UUID

from sales.domain.model import (
    CategoryRef,
    Channel,
    Customer,
    Expense,
    Order,
    OrderStatus,
    Payment,
    PaymentMethod,
    PaymentStatus,
    ProductRef,
    Review,
    ReviewSummary,
    Sale,
    ShopProfile,
)


class ShopRepository(Protocol):
    def lock(self, shop_id: UUID) -> ShopProfile:
        """The shop's row, created empty if unknown, locked until commit (concurrent events)."""
        ...

    def get(self, shop_id: UUID) -> ShopProfile | None: ...
    def by_slug(self, slug: str) -> ShopProfile | None:
        """The shop that has this subdomain. Needs a system unit of work (shops are tenant-scoped)."""
        ...

    def save(self, shop: ShopProfile) -> None: ...


class ProductRepository(Protocol):
    def get(self, product_id: UUID, *, lock: bool = False) -> ProductRef | None: ...
    def by_variant(self, variant_id: UUID) -> ProductRef | None: ...
    def upsert(self, product: ProductRef) -> None: ...
    def on_sale(self, shop_id: UUID, limit: int) -> list[ProductRef]:
        """Active products with at least one variant, by name."""
        ...


class CategoryRepository(Protocol):
    def get(self, category_id: UUID) -> CategoryRef | None: ...
    def upsert(self, category: CategoryRef) -> None: ...
    def for_shop(self, shop_id: UUID) -> list[CategoryRef]: ...


class AvailabilityRepository(Protocol):
    """Units available per variant and location, from inventory.stock.changed.v1 (a hint for the pages:
    inventory's hold is what counts)."""

    def set(self, variant_id: UUID, location_id: UUID, available: int, version: int) -> None: ...
    def available(self, variant_ids: list[UUID]) -> dict[UUID, int]: ...


class CustomerRepository(Protocol):
    def get(self, customer_id: UUID, *, for_update: bool = False) -> Customer | None: ...
    def by_phone(self, phone: str, *, for_update: bool = False) -> Customer | None: ...
    def by_email(self, email: str) -> Customer | None: ...
    def same_person(self, phone: str) -> list[Customer]: ...  # every shop's record (system unit of work)
    def add(self, customer: Customer) -> None: ...
    def save(self, customer: Customer) -> None: ...
    def search(self, *, q: str | None, after: UUID | None, limit: int) -> list[Customer]: ...
    def by_ids(self, ids: list[UUID]) -> list[Customer]: ...
    def with_whatsapp_consent(self, *, limit: int) -> list[Customer]:
        """The shop's customers whose WhatsApp consent is `granted` (newest first)."""
        ...


class OrderRepository(Protocol):
    def get(self, order_id: UUID, *, for_update: bool = False) -> Order | None: ...
    def by_token(self, token: str) -> Order | None: ...
    def by_courier_token(self, token: str) -> Order | None: ...
    def add(self, order: Order) -> None: ...
    def save(self, order: Order) -> None: ...
    def search(
        self,
        *,
        status: OrderStatus | None,
        channel: Channel | None,
        customer_id: UUID | None,
        after: UUID | None,
        limit: int,
    ) -> list[Order]: ...
    def overdue(self, now: datetime, limit: int) -> list[Order]:
        """Open orders past their payment deadline (system unit of work: of every shop)."""
        ...

    def created_between(self, start: datetime, end: datetime) -> list[Order]:
        """Orders (carts) placed with `start <= created_at < end`, whatever their status."""
        ...

    def due_for_review(self, before: datetime, limit: int) -> list[Order]:
        """Paid orders not yet invited to review whose delivery (or payment) is older than `before`
        (system unit of work: of every shop)."""
        ...


class ReviewRepository(Protocol):
    def get(self, review_id: UUID) -> Review | None: ...
    def for_order_product(self, order_id: UUID, product_id: UUID) -> Review | None: ...
    def for_order(self, order_id: UUID) -> list[Review]: ...
    def upsert(self, review: Review) -> None: ...
    def for_product(self, product_id: UUID, *, visible_only: bool, limit: int) -> list[Review]:
        """Newest first."""
        ...

    def recent(self, *, limit: int) -> list[Review]:
        """The shop's reviews of every product, newest first (back-office)."""
        ...

    def summaries(self, product_ids: list[UUID]) -> dict[UUID, ReviewSummary]:
        """Visible reviews only."""
        ...


class PaymentRepository(Protocol):
    def get(self, payment_id: UUID, *, for_update: bool = False) -> Payment | None: ...
    def for_order(self, order_id: UUID) -> list[Payment]: ...
    def add(self, payment: Payment) -> None: ...
    def save(self, payment: Payment) -> None: ...
    def search(self, *, status: PaymentStatus | None, after: UUID | None, limit: int) -> list[Payment]: ...


class SaleRepository(Protocol):
    def get(self, sale_id: UUID) -> Sale | None: ...
    def for_order(self, order_id: UUID) -> Sale | None: ...
    def by_token(self, token: str) -> Sale | None: ...
    def add(self, sale: Sale) -> None: ...
    def search(
        self, *, channel: Channel | None, customer_id: UUID | None, after: UUID | None, limit: int
    ) -> list[Sale]: ...
    def between(self, start: datetime, end: datetime) -> list[Sale]:
        """Sales paid with `start <= paid_at < end`."""
        ...


class ExpenseRepository(Protocol):
    def get(self, expense_id: UUID) -> Expense | None: ...
    def add(self, expense: Expense) -> None: ...
    def delete(self, expense_id: UUID) -> None: ...
    def between(self, start: date, end: date) -> list[Expense]:
        """Charges with `start <= spent_on < end`, newest first."""
        ...


class Counters(Protocol):
    def next(self, shop_id: UUID, key: str) -> int:
        """1, 2, 3… per shop and key (`order`, `receipt:2026`), without gaps from concurrent calls."""
        ...


class SalesUnitOfWork(Protocol):
    shops: ShopRepository
    products: ProductRepository
    categories: CategoryRepository
    availability: AvailabilityRepository
    customers: CustomerRepository
    orders: OrderRepository
    payments: PaymentRepository
    sales: SaleRepository
    reviews: ReviewRepository
    expenses: ExpenseRepository
    counters: Counters

    def __enter__(self) -> Self: ...
    def __exit__(self, *exc: object) -> None: ...
    def commit(self) -> None: ...
    def inbox_seen(self, message_id: str, consumer: str) -> bool: ...
    def mark_inbox(self, message_id: str, consumer: str, message_type: str) -> None: ...


class UowFactory(Protocol):
    def __call__(self, shop_id: UUID | None = None, *, system: bool = False) -> SalesUnitOfWork: ...


@dataclass(frozen=True)
class Checkout:
    provider_ref: str
    checkout_url: str  # where the customer pays (the participant's page, Stripe Checkout, or the dev sandbox)
    qr_payload: str | None = None  # what the QR code encodes, when it is not the checkout URL (SPI)


class PaymentGateway(Protocol):
    """Starts an online payment at SPI or Stripe (ADR-0010); the confirmation arrives later."""

    def available(self, method: PaymentMethod) -> bool: ...
    def start(self, payment: Payment, order: Order, shop: ShopProfile) -> Checkout: ...


class ConsentMessenger(Protocol):
    """Sends the opt-in request: a WhatsApp message *template approved by Meta*, with Yes / No buttons."""

    def send_optin(self, *, phone: str, shop_name: str, customer_id: UUID, language: str) -> str:
        """Returns the provider's message id; raises when the message could not be sent."""
        ...


class NewsMessenger(Protocol):
    """Sends a product announcement: a WhatsApp *template approved by Meta* (shop, product, link)."""

    def send_news(self, *, phone: str, shop_name: str, product_name: str, link: str, language: str) -> str:
        """Returns the provider's message id; raises when the message could not be sent."""
        ...


class OrderMailer(Protocol):
    """Emails the customer about their order (Europe): received and being prepared, then shipped."""

    def send_received(self, *, order: Order, shop: ShopProfile, status_url: str) -> None: ...
    def send_shipped(self, *, order: Order, shop: ShopProfile, status_url: str) -> None: ...
    def send_review_invitation(
        self, *, order: Order, shop: ShopProfile, products: list[str], review_url: str
    ) -> None: ...


class ReceiptRenderer(Protocol):
    def pdf(self, sale: Sale, shop: ShopProfile) -> bytes: ...
