from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from gnango_db.uow import SqlUnitOfWork, TrackingRepository
from gnango_kernel.errors import VersionConflict
from gnango_kernel.markets import Market
from gnango_kernel.money import Currency, Money
from sqlalchemy import Engine, func, or_, text
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, col, delete, select

from sales.domain.model import (
    OPEN_STATUSES,
    Buyer,
    CategoryRef,
    Channel,
    ConsentSource,
    Customer,
    DeliveryAddress,
    DeliveryOption,
    Expense,
    ExpenseCategory,
    Order,
    OrderLine,
    OrderStatus,
    Payment,
    PaymentMethod,
    PaymentStatus,
    ProductRef,
    Review,
    ReviewSummary,
    Sale,
    ShopProfile,
    VariantInfo,
    WhatsAppConsent,
)
from sales.infrastructure.tables import (
    AvailabilityRow,
    CategoryRefRow,
    CounterRow,
    CustomerRow,
    ExpenseRow,
    OrderRow,
    PaymentRow,
    ProductRefRow,
    ReviewRow,
    SaleRow,
    ShopProfileRow,
    VariantRefRow,
)


def _money(d: dict[str, Any]) -> Money:
    return Money(int(d["amount"]), Currency(d["currency"]))


def _locked(session: Session, table: Any, item_id: UUID, version: int) -> Any:
    row = session.get(table, item_id, with_for_update=True, populate_existing=True)
    if row is None or row.version != version:
        raise VersionConflict("modified by someone else")
    return row


# --- serialization ---------------------------------------------------------------------------------------
def _lines_dict(lines: list[OrderLine]) -> list[dict[str, Any]]:
    return [
        {
            "variant_id": str(x.variant_id),
            "product_id": str(x.product_id) if x.product_id else None,
            "label": x.label,
            "quantity": x.quantity,
            "unit_price": x.unit_price.as_dict(),
            "tax_rate": str(x.tax_rate),
            "image": x.image,
        }
        for x in lines
    ]


def _lines_of(rows: list[dict[str, Any]]) -> list[OrderLine]:
    return [
        OrderLine(
            UUID(x["variant_id"]),
            UUID(x["product_id"]) if x.get("product_id") else None,
            x["label"],
            int(x["quantity"]),
            _money(x["unit_price"]),
            Decimal(str(x.get("tax_rate") or 0)),
            x.get("image"),
        )
        for x in rows
    ]


def _buyer_dict(b: Buyer) -> dict[str, Any]:
    return {
        "customer_id": str(b.customer_id),
        "name": b.name,
        "phone": b.phone,
        "social_handle": b.social_handle,
        "email": b.email,
    }


def _buyer_of(d: dict[str, Any]) -> Buyer:
    return Buyer(UUID(d["customer_id"]), d["name"], d["phone"], d.get("social_handle"), d.get("email"))


# --- projections -----------------------------------------------------------------------------------------
class SqlShops:
    def __init__(self, s: Session) -> None:
        self._s = s

    def lock(self, shop_id: UUID) -> ShopProfile:
        row = ShopProfileRow(shop_id=shop_id)
        self._s.execute(
            insert(ShopProfileRow)
            .values(shop_id=shop_id, name="", dt_created=row.dt_created, dt_updated=row.dt_updated)
            .on_conflict_do_nothing(index_elements=["shop_id"])
        )
        locked = self._s.get(ShopProfileRow, shop_id, with_for_update=True, populate_existing=True)
        assert locked is not None
        return self._of(locked)

    @staticmethod
    def _of(r: ShopProfileRow) -> ShopProfile:
        return ShopProfile(
            shop_id=r.shop_id,
            name=r.name,
            currency=Currency(r.currency) if r.currency else None,
            country=r.country,
            market=Market(r.market) if r.market else None,
            features=frozenset(r.features or ()),
            blocked=r.blocked,
            plan_ends_at=r.plan_ends_at,
            subscription_version=r.subscription_version,
            stripe_account_id=r.stripe_account_id,
            spi_merchant_id=r.spi_merchant_id,
            delivery_fee=r.delivery_fee,
            free_delivery_from=r.free_delivery_from,
            express_fee=r.express_fee,
            tax_rate=r.tax_rate,
            slug=r.slug,
            logo=r.logo,
            manual_payments=dict(r.manual_payments or {}),
        )

    def get(self, shop_id: UUID) -> ShopProfile | None:
        row = self._s.get(ShopProfileRow, shop_id)
        return self._of(row) if row else None

    def by_slug(self, slug: str) -> ShopProfile | None:
        row = self._s.exec(select(ShopProfileRow).where(ShopProfileRow.slug == slug)).first()
        return self._of(row) if row else None

    def save(self, shop: ShopProfile) -> None:
        row = self._s.get(ShopProfileRow, shop.shop_id) or ShopProfileRow(shop_id=shop.shop_id)
        row.name, row.country = shop.name[:120], shop.country
        row.currency = shop.currency.value if shop.currency else None
        row.market = shop.market.value if shop.market else None
        row.features = sorted(shop.features)
        row.blocked, row.plan_ends_at = shop.blocked, shop.plan_ends_at
        row.subscription_version = shop.subscription_version
        row.stripe_account_id = shop.stripe_account_id
        row.spi_merchant_id = shop.spi_merchant_id
        row.delivery_fee, row.free_delivery_from = shop.delivery_fee, shop.free_delivery_from
        row.express_fee = shop.express_fee
        row.tax_rate = shop.tax_rate
        row.slug = shop.slug
        row.logo = shop.logo
        row.manual_payments = dict(shop.manual_payments)
        self._s.add(row)


class SqlCategories:
    def __init__(self, s: Session) -> None:
        self._s = s

    @staticmethod
    def _of(r: CategoryRefRow) -> CategoryRef:
        return CategoryRef(r.category_id, r.shop_id, r.name, r.parent_id, r.version)

    def get(self, category_id: UUID) -> CategoryRef | None:
        row = self._s.get(CategoryRefRow, category_id)
        return self._of(row) if row else None

    def upsert(self, c: CategoryRef) -> None:
        row = self._s.get(CategoryRefRow, c.category_id) or CategoryRefRow(
            category_id=c.category_id, shop_id=c.shop_id, name=c.name
        )
        row.name, row.parent_id, row.version = c.name[:80], c.parent_id, c.version
        self._s.add(row)

    def for_shop(self, shop_id: UUID) -> list[CategoryRef]:
        rows = self._s.exec(select(CategoryRefRow).where(CategoryRefRow.shop_id == shop_id)).all()
        return [self._of(r) for r in rows]


class SqlProducts:
    def __init__(self, s: Session) -> None:
        self._s = s

    @staticmethod
    def _of(r: ProductRefRow) -> ProductRef:
        return ProductRef(
            product_id=r.product_id,
            shop_id=r.shop_id,
            name=r.name,
            description=r.description,
            brand=r.brand,
            images=list(r.images),
            video=r.video,
            active=r.active,
            published=r.published,
            variants={
                UUID(k): VariantInfo(
                    sku=v.get("sku", ""),
                    attributes=dict(v.get("attributes") or {}),
                    prices=tuple(_money(p) for p in v.get("prices") or []),
                    title=v.get("title"),
                )
                for k, v in r.variants.items()
            },
            version=r.version,
            tax_rate=r.tax_rate,
            category_id=r.category_id,
        )

    def get(self, product_id: UUID, *, lock: bool = False) -> ProductRef | None:
        row = self._s.get(ProductRefRow, product_id, with_for_update=lock, populate_existing=lock)
        return self._of(row) if row else None

    def by_variant(self, variant_id: UUID) -> ProductRef | None:
        ref = self._s.get(VariantRefRow, variant_id)
        return self.get(ref.product_id) if ref else None

    def on_sale(self, shop_id: UUID, limit: int) -> list[ProductRef]:
        rows = self._s.exec(
            select(ProductRefRow)
            .where(
                ProductRefRow.shop_id == shop_id,
                col(ProductRefRow.active).is_(True),
                col(ProductRefRow.published).is_(True),
            )
            .order_by(func.lower(ProductRefRow.name))
        ).all()
        return [self._of(r) for r in rows if r.variants][:limit]

    def upsert(self, p: ProductRef) -> None:
        row = self._s.get(ProductRefRow, p.product_id) or ProductRefRow(
            product_id=p.product_id, shop_id=p.shop_id, name=p.name
        )
        row.name, row.description, row.brand = p.name[:200], p.description, p.brand
        row.category_id = p.category_id
        row.images, row.active, row.version = list(p.images), p.active, p.version
        row.video = p.video
        row.published = p.published
        row.tax_rate = p.tax_rate
        row.variants = {
            str(k): {
                "sku": v.sku,
                "attributes": v.attributes,
                "title": v.title,
                "prices": [m.as_dict() for m in v.prices],
            }
            for k, v in p.variants.items()
        }
        self._s.add(row)
        self._s.exec(delete(VariantRefRow).where(col(VariantRefRow.product_id) == p.product_id))  # type: ignore[call-overload]
        for variant_id in p.variants:
            self._s.merge(VariantRefRow(variant_id=variant_id, shop_id=p.shop_id, product_id=p.product_id))


class SqlAvailability:
    def __init__(self, s: Session, shop_id: UUID | None) -> None:
        self._s, self._shop = s, shop_id

    def set(self, variant_id: UUID, location_id: UUID, available: int, version: int) -> None:
        row = self._s.get(AvailabilityRow, (variant_id, location_id), with_for_update=True)
        if row is not None and version and row.version > version:
            return  # arrived late
        if row is None:
            assert self._shop is not None
            row = AvailabilityRow(variant_id=variant_id, location_id=location_id, shop_id=self._shop)
        row.available, row.version = available, version
        self._s.add(row)

    def available(self, variant_ids: list[UUID]) -> dict[UUID, int]:
        if not variant_ids:
            return {}
        rows = self._s.exec(
            select(AvailabilityRow.variant_id, func.sum(AvailabilityRow.available))
            .where(col(AvailabilityRow.variant_id).in_(variant_ids))
            .group_by(AvailabilityRow.variant_id)  # type: ignore[arg-type]
        ).all()
        return {v: int(n or 0) for v, n in rows}


# --- the customer book -----------------------------------------------------------------------------------
def _customer(r: CustomerRow) -> Customer:
    return Customer(
        id=r.id,
        shop_id=r.shop_id,
        phone=r.phone,
        name=r.name,
        created_at=r.created_at,
        email=r.email,
        country=r.country,
        city=r.city,
        socials=dict(r.socials),
        notes=r.notes,
        whatsapp_consent=WhatsAppConsent(r.whatsapp_consent),
        whatsapp_consent_at=r.whatsapp_consent_at,
        whatsapp_consent_source=ConsentSource(r.whatsapp_consent_source)
        if r.whatsapp_consent_source
        else None,
        orders_count=r.orders_count,
        total_spent=(
            Money(r.total_spent_amount, Currency(r.total_spent_currency))
            if r.total_spent_amount is not None and r.total_spent_currency
            else None
        ),
        first_purchase_at=r.first_purchase_at,
        last_purchase_at=r.last_purchase_at,
        version=r.version,
    )


class SqlCustomers(TrackingRepository):
    def __init__(self, s: Session) -> None:
        super().__init__()
        self._s = s

    def get(self, customer_id: UUID, *, for_update: bool = False) -> Customer | None:
        row = self._s.get(CustomerRow, customer_id, with_for_update=for_update, populate_existing=for_update)
        return self._track(_customer(row)) if row else None

    def by_phone(self, phone: str, *, for_update: bool = False) -> Customer | None:
        stmt = select(CustomerRow).where(CustomerRow.phone == phone)
        row = self._s.exec(stmt.with_for_update() if for_update else stmt).first()
        return self._track(_customer(row)) if row else None

    def by_ids(self, ids: list[UUID]) -> list[Customer]:
        if not ids:
            return []
        rows = self._s.exec(select(CustomerRow).where(col(CustomerRow.id).in_(ids))).all()
        return [_customer(r) for r in rows]

    def same_person(self, phone: str) -> list[Customer]:
        rows = self._s.exec(select(CustomerRow).where(CustomerRow.phone == phone)).all()
        return [_customer(r) for r in rows]

    def with_whatsapp_consent(self, *, limit: int) -> list[Customer]:
        stmt = select(CustomerRow).where(CustomerRow.whatsapp_consent == "granted")
        rows = self._s.exec(stmt.order_by(col(CustomerRow.id).desc()).limit(limit)).all()
        return [_customer(r) for r in rows]

    def by_email(self, email: str) -> Customer | None:
        row = self._s.exec(select(CustomerRow).where(CustomerRow.email == email.lower())).first()
        return self._track(_customer(row)) if row else None

    def add(self, c: Customer) -> None:
        self._write(
            CustomerRow(id=c.id, shop_id=c.shop_id, phone=c.phone, name=c.name, created_at=c.created_at), c
        )
        self._track(c)

    def save(self, c: Customer) -> None:
        row = _locked(self._s, CustomerRow, c.id, c.version)
        c.version += 1
        self._write(row, c)
        self._track(c)

    def _write(self, row: CustomerRow, c: Customer) -> None:
        row.name, row.email, row.socials, row.notes = c.name, c.email, dict(c.socials), c.notes
        row.country, row.city = c.country, c.city
        row.whatsapp_consent = c.whatsapp_consent.value
        row.whatsapp_consent_at = c.whatsapp_consent_at
        row.whatsapp_consent_source = c.whatsapp_consent_source.value if c.whatsapp_consent_source else None
        row.orders_count = c.orders_count
        row.total_spent_amount = c.total_spent.amount_minor if c.total_spent else None
        row.total_spent_currency = c.total_spent.currency.value if c.total_spent else None
        row.first_purchase_at, row.last_purchase_at, row.version = (
            c.first_purchase_at,
            c.last_purchase_at,
            c.version,
        )
        self._s.add(row)

    def search(self, *, q: str | None, after: UUID | None, limit: int) -> list[Customer]:
        stmt = select(CustomerRow)
        if q:
            like = f"%{q.replace('%', '').replace('_', '')}%"
            stmt = stmt.where(
                or_(
                    col(CustomerRow.name).ilike(like),
                    col(CustomerRow.phone).like(like),
                    text("CAST(customers.socials AS TEXT) ILIKE :like").bindparams(like=like),
                )
            )
        if after:
            stmt = stmt.where(CustomerRow.id < after)
        rows = self._s.exec(stmt.order_by(col(CustomerRow.id).desc()).limit(limit)).all()
        return [_customer(r) for r in rows]


# --- orders, payments, sales -----------------------------------------------------------------------------
def _order(r: OrderRow) -> Order:
    return Order(
        id=r.id,
        shop_id=r.shop_id,
        number=r.number,
        channel=Channel(r.channel),
        buyer=_buyer_of(r.buyer),
        lines=_lines_of(r.lines),
        currency=Currency(r.currency),
        created_at=r.created_at,
        status=OrderStatus(r.status),
        token=r.token,
        expires_at=r.expires_at,
        campaign_id=r.campaign_id,
        created_by=r.created_by,
        note=r.note,
        paid_at=r.paid_at,
        closed_reason=r.closed_reason,
        shortages=list(r.shortages),
        delivery=DeliveryAddress(**r.delivery) if r.delivery else None,
        delivery_fee=Money(r.delivery_fee_amount, Currency(r.currency)) if r.delivery_fee_amount else None,
        delivery_option=DeliveryOption(r.delivery_option),
        pay_on_delivery=r.pay_on_delivery,
        courier_token=r.courier_token,
        courier_phone=r.courier_phone,
        courier_fee=r.courier_fee,
        courier_settled_at=r.courier_settled_at,
        language=r.language,
        carrier=r.carrier,
        tracking_code=r.tracking_code,
        tracking_url=r.tracking_url,
        shipped_at=r.shipped_at,
        delivered_at=r.delivered_at,
        review_invited_at=r.review_invited_at,
        delivery_tax_rate=r.delivery_tax_rate,
        version=r.version,
        hold_ended_at=r.hold_ended_at,
    )


class SqlOrders(TrackingRepository):
    def __init__(self, s: Session) -> None:
        super().__init__()
        self._s = s

    def get(self, order_id: UUID, *, for_update: bool = False) -> Order | None:
        row = self._s.get(OrderRow, order_id, with_for_update=for_update, populate_existing=for_update)
        return self._track(_order(row)) if row else None

    def by_token(self, token: str) -> Order | None:
        row = self._s.exec(select(OrderRow).where(OrderRow.token == token)).first()
        return self._track(_order(row)) if row else None

    def by_courier_token(self, token: str) -> Order | None:
        row = self._s.exec(select(OrderRow).where(OrderRow.courier_token == token)).first()
        return self._track(_order(row)) if row else None

    def add(self, o: Order) -> None:
        row = OrderRow(
            id=o.id,
            shop_id=o.shop_id,
            number=o.number,
            token=o.token,
            channel=o.channel.value,
            status=o.status.value,
            customer_id=o.buyer.customer_id,
            currency=o.currency.value,
            created_at=o.created_at,
            campaign_id=o.campaign_id,
            created_by=o.created_by,
        )
        self._write(row, o)
        self._track(o)

    def save(self, o: Order) -> None:
        row = _locked(self._s, OrderRow, o.id, o.version)
        o.version += 1
        self._write(row, o)
        self._track(o)

    def _write(self, row: OrderRow, o: Order) -> None:
        row.status, row.buyer, row.lines = o.status.value, _buyer_dict(o.buyer), _lines_dict(o.lines)
        row.total_amount, row.expires_at, row.note = o.total.amount_minor, o.expires_at, o.note
        row.paid_at, row.closed_reason, row.shortages = o.paid_at, o.closed_reason, list(o.shortages)
        row.delivery = o.delivery.as_dict() if o.delivery else None
        row.delivery_fee_amount = o.delivery_fee.amount_minor if o.delivery_fee else 0
        row.delivery_option = o.delivery_option.value
        row.delivery_tax_rate = o.delivery_tax_rate
        row.pay_on_delivery, row.courier_token = o.pay_on_delivery, o.courier_token
        row.courier_phone, row.courier_fee = o.courier_phone, o.courier_fee
        row.courier_settled_at = o.courier_settled_at
        row.language, row.carrier = o.language, o.carrier
        row.tracking_code, row.tracking_url, row.shipped_at = o.tracking_code, o.tracking_url, o.shipped_at
        row.delivered_at = o.delivered_at
        row.review_invited_at = o.review_invited_at
        row.hold_ended_at = o.hold_ended_at
        row.version = o.version
        self._s.add(row)

    def search(
        self,
        *,
        status: OrderStatus | None,
        channel: Channel | None,
        customer_id: UUID | None,
        after: UUID | None,
        limit: int,
    ) -> list[Order]:
        stmt = select(OrderRow)
        if status:
            stmt = stmt.where(OrderRow.status == status.value)
        if channel:
            stmt = stmt.where(OrderRow.channel == channel.value)
        if customer_id:
            stmt = stmt.where(OrderRow.customer_id == customer_id)
        if after:
            stmt = stmt.where(OrderRow.id < after)
        return [_order(r) for r in self._s.exec(stmt.order_by(col(OrderRow.id).desc()).limit(limit)).all()]

    def created_between(self, start: datetime, end: datetime) -> list[Order]:
        stmt = select(OrderRow).where(col(OrderRow.created_at) >= start, col(OrderRow.created_at) < end)
        return [_order(r) for r in self._s.exec(stmt.order_by(col(OrderRow.created_at))).all()]

    def overdue(self, now: datetime, limit: int) -> list[Order]:
        stmt = (
            select(OrderRow)
            .where(col(OrderRow.status).in_([s.value for s in OPEN_STATUSES]))
            .where(col(OrderRow.expires_at) <= now)
            .order_by(col(OrderRow.expires_at))
            .limit(limit)
        )
        return [_order(r) for r in self._s.exec(stmt).all()]

    def due_for_review(self, before: datetime, limit: int) -> list[Order]:
        ready = func.coalesce(OrderRow.delivered_at, OrderRow.shipped_at, OrderRow.paid_at)
        stmt = (
            select(OrderRow)
            .where(OrderRow.status == OrderStatus.PAID.value, col(OrderRow.review_invited_at).is_(None))
            .where(ready <= before)
            .order_by(ready)
            .limit(limit)
        )
        return [_order(r) for r in self._s.exec(stmt).all()]


def _review(r: ReviewRow) -> Review:
    return Review(
        id=r.id,
        shop_id=r.shop_id,
        product_id=r.product_id,
        order_id=r.order_id,
        author=r.author,
        rating=r.rating,
        comment=r.comment,
        created_at=r.created_at,
        hidden=r.hidden,
    )


class SqlReviews:
    def __init__(self, s: Session) -> None:
        self._s = s

    def get(self, review_id: UUID) -> Review | None:
        row = self._s.get(ReviewRow, review_id)
        return _review(row) if row else None

    def for_order_product(self, order_id: UUID, product_id: UUID) -> Review | None:
        row = self._s.exec(
            select(ReviewRow).where(ReviewRow.order_id == order_id, ReviewRow.product_id == product_id)
        ).first()
        return _review(row) if row else None

    def for_order(self, order_id: UUID) -> list[Review]:
        rows = self._s.exec(select(ReviewRow).where(ReviewRow.order_id == order_id)).all()
        return [_review(r) for r in rows]

    def upsert(self, review: Review) -> None:
        row = self._s.get(ReviewRow, review.id) or ReviewRow(
            id=review.id,
            shop_id=review.shop_id,
            product_id=review.product_id,
            order_id=review.order_id,
            author=review.author,
            rating=review.rating,
            created_at=review.created_at,
        )
        row.rating, row.comment, row.hidden = review.rating, review.comment, review.hidden
        self._s.add(row)
        self._s.flush()

    def for_product(self, product_id: UUID, *, visible_only: bool, limit: int) -> list[Review]:
        stmt = select(ReviewRow).where(ReviewRow.product_id == product_id)
        if visible_only:
            stmt = stmt.where(col(ReviewRow.hidden).is_(False))
        rows = self._s.exec(stmt.order_by(col(ReviewRow.created_at).desc()).limit(limit)).all()
        return [_review(r) for r in rows]

    def recent(self, *, limit: int) -> list[Review]:
        rows = self._s.exec(select(ReviewRow).order_by(col(ReviewRow.created_at).desc()).limit(limit)).all()
        return [_review(r) for r in rows]

    def summaries(self, product_ids: list[UUID]) -> dict[UUID, ReviewSummary]:
        if not product_ids:
            return {}
        rows = self._s.exec(
            select(ReviewRow.product_id, func.count(), func.avg(ReviewRow.rating))
            .where(col(ReviewRow.product_id).in_(product_ids), col(ReviewRow.hidden).is_(False))
            .group_by(col(ReviewRow.product_id))
        ).all()
        return {pid: ReviewSummary(int(n), round(float(avg), 1)) for pid, n, avg in rows}


def _payment(r: PaymentRow) -> Payment:
    return Payment(
        id=r.id,
        shop_id=r.shop_id,
        order_id=r.order_id,
        method=PaymentMethod(r.method),
        amount=Money(r.amount, Currency(r.currency)),
        created_at=r.created_at,
        status=PaymentStatus(r.status),
        provider_ref=r.provider_ref,
        checkout_url=r.checkout_url,
        qr_payload=r.qr_payload,
        confirmed_at=r.confirmed_at,
        failure_reason=r.failure_reason,
        version=r.version,
    )


class SqlPayments(TrackingRepository):
    def __init__(self, s: Session) -> None:
        super().__init__()
        self._s = s

    def get(self, payment_id: UUID, *, for_update: bool = False) -> Payment | None:
        row = self._s.get(PaymentRow, payment_id, with_for_update=for_update, populate_existing=for_update)
        return self._track(_payment(row)) if row else None

    def for_order(self, order_id: UUID) -> list[Payment]:
        rows = self._s.exec(
            select(PaymentRow).where(PaymentRow.order_id == order_id).order_by(col(PaymentRow.id))
        ).all()
        return [self._track(_payment(r)) for r in rows]

    def add(self, p: Payment) -> None:
        row = PaymentRow(
            id=p.id,
            shop_id=p.shop_id,
            order_id=p.order_id,
            method=p.method.value,
            status=p.status.value,
            amount=p.amount.amount_minor,
            currency=p.amount.currency.value,
            created_at=p.created_at,
        )
        self._write(row, p)
        self._track(p)

    def save(self, p: Payment) -> None:
        row = _locked(self._s, PaymentRow, p.id, p.version)
        p.version += 1
        self._write(row, p)
        self._track(p)

    def _write(self, row: PaymentRow, p: Payment) -> None:
        row.status, row.provider_ref, row.checkout_url = p.status.value, p.provider_ref, p.checkout_url
        row.qr_payload = p.qr_payload
        row.confirmed_at, row.failure_reason, row.version = p.confirmed_at, p.failure_reason, p.version
        self._s.add(row)

    def search(self, *, status: PaymentStatus | None, after: UUID | None, limit: int) -> list[Payment]:
        stmt = select(PaymentRow)
        if status:
            stmt = stmt.where(PaymentRow.status == status.value)
        if after:
            stmt = stmt.where(PaymentRow.id < after)
        return [
            _payment(r) for r in self._s.exec(stmt.order_by(col(PaymentRow.id).desc()).limit(limit)).all()
        ]


def _sale(r: SaleRow) -> Sale:
    return Sale(
        id=r.id,
        shop_id=r.shop_id,
        order_id=r.order_id,
        order_number=r.order_number,
        receipt_number=r.receipt_number,
        channel=Channel(r.channel),
        buyer=_buyer_of(r.buyer),
        lines=_lines_of(r.lines),
        total=Money(r.total_amount, Currency(r.currency)),
        payment_method=PaymentMethod(r.payment_method),
        paid_at=r.paid_at,
        campaign_id=r.campaign_id,
        sold_by=r.sold_by,
        token=r.token,
        delivery_fee=Money(r.delivery_fee_amount, Currency(r.currency)) if r.delivery_fee_amount else None,
        delivery_option=DeliveryOption(r.delivery_option),
        delivery_tax_rate=r.delivery_tax_rate,
        version=r.version,
    )


class SqlSales(TrackingRepository):
    def __init__(self, s: Session) -> None:
        super().__init__()
        self._s = s

    def get(self, sale_id: UUID) -> Sale | None:
        row = self._s.get(SaleRow, sale_id)
        return _sale(row) if row else None

    def for_order(self, order_id: UUID) -> Sale | None:
        row = self._s.exec(select(SaleRow).where(SaleRow.order_id == order_id)).first()
        return _sale(row) if row else None

    def by_token(self, token: str) -> Sale | None:
        row = self._s.exec(select(SaleRow).where(SaleRow.token == token)).first()
        return _sale(row) if row else None

    def add(self, s: Sale) -> None:
        self._s.add(
            SaleRow(
                id=s.id,
                shop_id=s.shop_id,
                order_id=s.order_id,
                order_number=s.order_number,
                receipt_number=s.receipt_number,
                token=s.token,
                channel=s.channel.value,
                customer_id=s.buyer.customer_id,
                buyer=_buyer_dict(s.buyer),
                lines=_lines_dict(s.lines),
                total_amount=s.total.amount_minor,
                currency=s.total.currency.value,
                payment_method=s.payment_method.value,
                paid_at=s.paid_at,
                campaign_id=s.campaign_id,
                sold_by=s.sold_by,
                delivery_fee_amount=s.delivery_fee.amount_minor if s.delivery_fee else 0,
                delivery_option=s.delivery_option.value,
                delivery_tax_rate=s.delivery_tax_rate,
                version=s.version,
            )
        )
        self._track(s)

    def search(
        self, *, channel: Channel | None, customer_id: UUID | None, after: UUID | None, limit: int
    ) -> list[Sale]:
        stmt = select(SaleRow)
        if channel:
            stmt = stmt.where(SaleRow.channel == channel.value)
        if customer_id:
            stmt = stmt.where(SaleRow.customer_id == customer_id)
        if after:
            stmt = stmt.where(SaleRow.id < after)
        return [_sale(r) for r in self._s.exec(stmt.order_by(col(SaleRow.id).desc()).limit(limit)).all()]

    def between(self, start: datetime, end: datetime) -> list[Sale]:
        stmt = select(SaleRow).where(col(SaleRow.paid_at) >= start, col(SaleRow.paid_at) < end)
        return [_sale(r) for r in self._s.exec(stmt.order_by(col(SaleRow.paid_at))).all()]


class SqlExpenses:
    def __init__(self, s: Session) -> None:
        self._s = s

    @staticmethod
    def _of(r: ExpenseRow) -> Expense:
        return Expense(
            r.id, r.shop_id, r.spent_on, ExpenseCategory(r.category), r.label,
            Money(r.amount, Currency(r.currency)), r.created_by,
        )  # fmt: skip

    def get(self, expense_id: UUID) -> Expense | None:
        row = self._s.get(ExpenseRow, expense_id)
        return self._of(row) if row else None

    def add(self, e: Expense) -> None:
        self._s.add(
            ExpenseRow(
                id=e.id, shop_id=e.shop_id, spent_on=e.spent_on, category=e.category.value, label=e.label,
                amount=e.amount.amount_minor, currency=e.amount.currency.value, created_by=e.created_by,
            )
        )  # fmt: skip

    def delete(self, expense_id: UUID) -> None:
        row = self._s.get(ExpenseRow, expense_id)
        if row:
            self._s.delete(row)

    def between(self, start: date, end: date) -> list[Expense]:
        stmt = select(ExpenseRow).where(col(ExpenseRow.spent_on) >= start, col(ExpenseRow.spent_on) < end)
        return [self._of(r) for r in self._s.exec(stmt.order_by(col(ExpenseRow.spent_on).desc())).all()]


class SqlCounters:
    def __init__(self, s: Session) -> None:
        self._s = s

    def next(self, shop_id: UUID, key: str) -> int:
        """Atomic: the row stays locked until commit, and a rollback gives the number back."""
        row = CounterRow(shop_id=shop_id, key=key)
        stmt = (
            insert(CounterRow)
            .values(shop_id=shop_id, key=key, value=1, dt_created=row.dt_created, dt_updated=row.dt_updated)
            .on_conflict_do_update(
                index_elements=["shop_id", "key"],
                set_={"value": CounterRow.__table__.c.value + 1},  # type: ignore[attr-defined]
            )
            .returning(CounterRow.__table__.c.value)  # type: ignore[attr-defined]
        )
        return int(self._s.execute(stmt).scalar_one())


class SqlSalesUow(SqlUnitOfWork):
    def _repositories(self, session: Session) -> list[TrackingRepository]:
        self.shops, self.products = SqlShops(session), SqlProducts(session)
        self.categories = SqlCategories(session)
        self.availability = SqlAvailability(session, self._shop_id)
        self.customers, self.orders = SqlCustomers(session), SqlOrders(session)
        self.payments, self.sales = SqlPayments(session), SqlSales(session)
        self.reviews = SqlReviews(session)
        self.expenses = SqlExpenses(session)
        self.counters = SqlCounters(session)
        return [self.customers, self.orders, self.payments, self.sales]


def sql_uow_factory(engine: Engine) -> Any:
    def factory(shop_id: UUID | None = None, *, system: bool = False) -> SqlSalesUow:
        return SqlSalesUow(engine, "sales", shop_id, system=system)

    return factory
