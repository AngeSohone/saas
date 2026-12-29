from __future__ import annotations

import re
from typing import Any
from uuid import UUID

from gnango_db.uow import SqlUnitOfWork, TrackingRepository
from gnango_kernel.errors import VersionConflict
from gnango_kernel.money import Currency, Money
from sqlalchemy import ColumnElement, Engine, func, literal_column, or_
from sqlmodel import Session, col, select

from catalog.domain.model import Category, Product, Provider, ShopLimits, ShopSettings, Variant
from catalog.domain.values import Barcode, QrCode, Sku, Unit
from catalog.infrastructure.tables import (
    CategoryRow,
    ProductRow,
    ProviderRow,
    ShopLimitsRow,
    ShopSettingsRow,
    VariantRow,
)

_PROVIDER_FIELDS = (
    "name",
    "contact_name",
    "phone",
    "email",
    "address",
    "payment_terms",
    "lead_time_days",
    "notes",
    "active",
)


_WORDS = re.compile(r"\w+")
FUZZY_THRESHOLD = 0.4  # pg_trgm word_similarity: "vliso" still finds "Wax Vlisco"


def text_search(document: Any, fuzzy_text: Any, q: str) -> tuple[ColumnElement[bool], ColumnElement[float]]:
    """PostgreSQL full-text search on a generated `search` tsvector (see migration 0002).

    Each word of `q` is a prefix (`wa` finds `Wax`), accents are ignored on both sides (gnango_unaccent),
    and a trigram word similarity on `fuzzy_text` (e.g. name + brand) tolerates small typos.
    Returns (condition, rank)."""
    folded_q = func.gnango_unaccent(func.lower(q))
    similarity = func.word_similarity(folded_q, func.gnango_unaccent(func.lower(fuzzy_text)))
    words = _WORDS.findall(q.lower())[:8]
    if not words:
        return similarity >= FUZZY_THRESHOLD, similarity
    query = func.to_tsquery(
        literal_column("'simple'::regconfig"), func.gnango_unaccent(" & ".join(f"{w}:*" for w in words))
    )
    matches = or_(document.op("@@")(query), similarity >= FUZZY_THRESHOLD)
    return matches, func.greatest(func.ts_rank(document, query), similarity)


def _lock(session: Session, table: Any, item_id: UUID, version: int) -> Any:
    row = session.get(table, item_id, with_for_update=True, populate_existing=True)
    if row is None or row.version != version:
        raise VersionConflict("resource was modified by someone else")
    return row


# --- products --------------------------------------------------------------------------------------------
def _variant(row: VariantRow) -> Variant:
    prices = [Money(int(p["amount"]), Currency(p["currency"])) for p in row.prices]
    cost = Money(row.cost_amount, Currency(row.cost_currency)) if row.cost_amount is not None else None
    return Variant(
        id=row.id,
        sku=Sku(row.sku),
        prices={p.currency: p for p in prices},
        attributes=dict(row.attributes),
        title=row.title,
        barcode=Barcode(row.barcode) if row.barcode else None,
        qr_code=QrCode(row.qr_code) if row.qr_code else None,
        min_stock=row.min_stock,
        active=row.active,
        cost_price=cost,
    )


def _product(row: ProductRow, variants: list[VariantRow]) -> Product:
    return Product(
        id=row.id,
        shop_id=row.shop_id,
        name=row.name,
        variants=[_variant(v) for v in variants],
        category_id=row.category_id,
        brand=row.brand,
        description=row.description,
        unit=Unit(row.unit),
        tax_rate=row.tax_rate,
        discount=dict(row.discount) if row.discount else None,
        images=list(row.images),
        video=row.video,
        active=row.active,
        published=row.published,
        provider_id=row.provider_id,
        version=row.version,
    )


class SqlProductRepository(TrackingRepository):
    def __init__(self, session: Session) -> None:
        super().__init__()
        self._s = session

    def _variants(self, product_ids: list[UUID]) -> dict[UUID, list[VariantRow]]:
        rows = (
            self._s.exec(
                select(VariantRow)
                .where(col(VariantRow.product_id).in_(product_ids))
                .order_by(VariantRow.position)
            ).all()
            if product_ids
            else []
        )
        grouped: dict[UUID, list[VariantRow]] = {pid: [] for pid in product_ids}
        for row in rows:
            grouped[row.product_id].append(row)
        return grouped

    def _load(self, rows: list[ProductRow]) -> list[Product]:
        variants = self._variants([r.id for r in rows])
        return [_product(r, variants[r.id]) for r in rows]

    def get(self, product_id: UUID) -> Product | None:
        row = self._s.get(ProductRow, product_id)
        return self._track(self._load([row])[0]) if row else None

    def by_variant(self, variant_id: UUID) -> Product | None:
        variant = self._s.get(VariantRow, variant_id)
        return self.get(variant.product_id) if variant else None

    def by_code(self, code: str) -> Product | None:
        variant = self._s.exec(
            select(VariantRow).where(
                or_(VariantRow.sku == code.upper(), VariantRow.barcode == code, VariantRow.qr_code == code)
            )
        ).first()
        if variant is None:
            return None
        row = self._s.get(ProductRow, variant.product_id)
        return self._load([row])[0] if row else None

    def count_active(self, ids: set[UUID] | None = None) -> int:  # row-level security keeps it to the shop
        stmt = select(func.count()).select_from(ProductRow).where(ProductRow.active)
        if ids is not None:
            stmt = stmt.where(col(ProductRow.id).in_(ids))
        return int(self._s.exec(stmt).one())

    def media_urls(self) -> set[str]:
        urls: set[str] = set()
        for images, video in self._s.exec(select(ProductRow.images, ProductRow.video)).all():
            urls.update(images or [])
            if video:
                urls.add(video)
        return urls

    def taken_qr_codes(self, codes: set[str], exclude_product: UUID | None = None) -> set[str]:
        stmt = select(VariantRow.qr_code).where(col(VariantRow.qr_code).in_(codes))
        if exclude_product:
            stmt = stmt.where(VariantRow.product_id != exclude_product)
        return {c for c in self._s.exec(stmt).all() if c}

    def taken_skus(self, skus: set[str], exclude_product: UUID | None = None) -> set[str]:
        stmt = select(VariantRow.sku).where(col(VariantRow.sku).in_(skus))
        if exclude_product:
            stmt = stmt.where(VariantRow.product_id != exclude_product)
        return set(self._s.exec(stmt).all())

    def search(
        self,
        *,
        q: str | None,
        category_id: UUID | None,
        active: bool | None,
        after: UUID | None,
        limit: int,
        provider_id: UUID | None = None,
    ) -> list[Product]:
        stmt = select(ProductRow)
        if active is not None:
            stmt = stmt.where(ProductRow.active == active)
        if category_id:
            stmt = stmt.where(ProductRow.category_id == category_id)
        if provider_id:
            stmt = stmt.where(ProductRow.provider_id == provider_id)
        if q:
            code = q.strip()
            by_code = select(VariantRow.product_id).where(
                or_(
                    col(VariantRow.sku).startswith(code.upper(), autoescape=True),
                    VariantRow.barcode == code,
                    VariantRow.qr_code == code,
                )
            )
            match, rank = text_search(
                literal_column("products.search"), func.concat_ws(" ", ProductRow.name, ProductRow.brand), q
            )
            stmt = stmt.where(or_(match, col(ProductRow.id).in_(by_code))).order_by(
                rank.desc(), ProductRow.id
            )
        else:
            if after:
                stmt = stmt.where(ProductRow.id > after)
            stmt = stmt.order_by(ProductRow.id)
        return self._load(list(self._s.exec(stmt.limit(limit)).all()))

    def add(self, product: Product) -> None:
        row = ProductRow(
            id=product.id,
            shop_id=product.shop_id,
            name=product.name,
            unit=product.unit.value,
            version=product.version,
        )
        self._s.add(row)
        self._write(product, row)
        self._track(product)

    def save(self, product: Product) -> None:
        row = _lock(self._s, ProductRow, product.id, product.version)
        product.version += 1
        self._write(product, row)
        self._track(product)

    def _write(self, product: Product, row: ProductRow | None) -> None:
        assert row is not None
        row.name, row.category_id, row.brand = product.name, product.category_id, product.brand
        row.description, row.unit, row.tax_rate = product.description, product.unit.value, product.tax_rate
        row.images, row.active, row.version = list(product.images), product.active, product.version
        row.video = product.video
        row.discount = dict(product.discount) if product.discount else None
        row.published = product.published
        row.provider_id = product.provider_id
        self._s.add(row)
        self._s.flush()
        existing = {v.id: v for v in self._variants([product.id])[product.id]}
        for position, v in enumerate(product.variants):
            vr = existing.pop(v.id, None) or VariantRow(
                id=v.id, shop_id=product.shop_id, product_id=product.id, sku=v.sku.value
            )
            vr.position, vr.sku, vr.barcode = position, v.sku.value, v.barcode.value if v.barcode else None
            vr.qr_code = v.qr_code.value if v.qr_code else None
            vr.attributes, vr.min_stock, vr.active = dict(v.attributes), v.min_stock, v.active
            vr.title = v.title
            vr.prices = [{"amount": p.amount_minor, "currency": p.currency.value} for p in v.prices.values()]
            vr.cost_amount = v.cost_price.amount_minor if v.cost_price else None
            vr.cost_currency = v.cost_price.currency.value if v.cost_price else None
            self._s.add(vr)
        for orphan in existing.values():  # variants are never hard-deleted by the domain, but stay consistent
            self._s.delete(orphan)


# --- categories & providers ------------------------------------------------------------------------------
class SqlCategoryRepository(TrackingRepository):
    def __init__(self, session: Session) -> None:
        super().__init__()
        self._s = session

    @staticmethod
    def _of(row: CategoryRow) -> Category:
        return Category(
            id=row.id,
            shop_id=row.shop_id,
            name=row.name,
            parent_id=row.parent_id,
            product_type=row.product_type,
            version=row.version,
        )

    def get(self, category_id: UUID) -> Category | None:
        row = self._s.get(CategoryRow, category_id)
        return self._track(self._of(row)) if row else None

    def all(self) -> list[Category]:
        return [self._of(r) for r in self._s.exec(select(CategoryRow)).all()]

    def add(self, category: Category) -> None:
        self._s.add(
            CategoryRow(
                id=category.id,
                shop_id=category.shop_id,
                name=category.name,
                parent_id=category.parent_id,
                product_type=category.product_type,
                version=category.version,
            )
        )
        self._track(category)

    def save(self, category: Category) -> None:
        row = _lock(self._s, CategoryRow, category.id, category.version)
        row.name, row.parent_id = category.name, category.parent_id
        row.product_type = category.product_type
        row.version = category.version = category.version + 1
        self._s.add(row)
        self._track(category)


class SqlProviderRepository(TrackingRepository):
    def __init__(self, session: Session) -> None:
        super().__init__()
        self._s = session

    @staticmethod
    def _of(row: ProviderRow) -> Provider:
        return Provider(
            id=row.id,
            shop_id=row.shop_id,
            version=row.version,
            **{f: getattr(row, f) for f in _PROVIDER_FIELDS},
        )

    def get(self, provider_id: UUID) -> Provider | None:
        row = self._s.get(ProviderRow, provider_id)
        return self._track(self._of(row)) if row else None

    def search(self, *, q: str | None, after: UUID | None, limit: int) -> list[Provider]:
        stmt = select(ProviderRow)
        if q:
            match, rank = text_search(
                literal_column("providers.search"),
                func.concat_ws(" ", ProviderRow.name, ProviderRow.contact_name),
                q,
            )
            stmt = stmt.where(match).order_by(rank.desc(), ProviderRow.id)
        else:
            if after:
                stmt = stmt.where(ProviderRow.id > after)
            stmt = stmt.order_by(ProviderRow.id)
        return [self._of(r) for r in self._s.exec(stmt.limit(limit)).all()]

    def add(self, provider: Provider) -> None:
        self._s.add(
            ProviderRow(
                id=provider.id,
                shop_id=provider.shop_id,
                version=provider.version,
                **{f: getattr(provider, f) for f in _PROVIDER_FIELDS},
            )
        )
        self._track(provider)

    def save(self, provider: Provider) -> None:
        row = _lock(self._s, ProviderRow, provider.id, provider.version)
        for f in _PROVIDER_FIELDS:
            setattr(row, f, getattr(provider, f))
        row.version = provider.version = provider.version + 1
        self._s.add(row)
        self._track(provider)


class SqlShopSettingsRepository:
    def __init__(self, session: Session) -> None:
        self._s = session

    def get(self, shop_id: UUID) -> ShopSettings | None:
        row = self._s.get(ShopSettingsRow, shop_id)
        return ShopSettings(row.shop_id, Currency(row.currency), row.tax_rate) if row else None

    def upsert(self, settings: ShopSettings) -> None:
        row = self._s.get(ShopSettingsRow, settings.shop_id) or ShopSettingsRow(
            shop_id=settings.shop_id, currency=settings.currency.value, tax_rate=settings.tax_rate
        )
        row.currency, row.tax_rate = settings.currency.value, settings.tax_rate
        self._s.add(row)


class SqlShopLimitsRepository:
    def __init__(self, session: Session) -> None:
        self._s = session

    def get(self, shop_id: UUID) -> ShopLimits | None:
        row = self._s.get(ShopLimitsRow, shop_id)
        return ShopLimits(row.shop_id, row.max_products, row.max_storage_mb, row.version) if row else None

    def upsert(self, limits: ShopLimits) -> None:
        row = self._s.get(ShopLimitsRow, limits.shop_id) or ShopLimitsRow(shop_id=limits.shop_id)
        row.max_products, row.max_storage_mb, row.version = (
            limits.max_products,
            limits.max_storage_mb,
            limits.version,
        )
        self._s.add(row)


class SqlCatalogUow(SqlUnitOfWork):
    products: SqlProductRepository
    categories: SqlCategoryRepository
    providers: SqlProviderRepository
    shop_settings: SqlShopSettingsRepository
    shop_limits: SqlShopLimitsRepository

    def _repositories(self, session: Session) -> list[TrackingRepository]:
        self.products = SqlProductRepository(session)
        self.categories = SqlCategoryRepository(session)
        self.providers = SqlProviderRepository(session)
        self.shop_settings = SqlShopSettingsRepository(session)
        self.shop_limits = SqlShopLimitsRepository(session)
        return [self.products, self.categories, self.providers]


def shops_with_products(engine: Engine) -> list[UUID]:
    """Every shop that has products (system session: across tenants, for operations commands)."""
    from gnango_db.base import open_session

    with open_session(engine, system=True) as s:
        return list(s.exec(select(ProductRow.shop_id).distinct()).all())


def sql_uow_factory(engine: Engine):  # type: ignore[no-untyped-def]
    def factory(shop_id: UUID | None = None, *, system: bool = False) -> SqlCatalogUow:
        return SqlCatalogUow(engine, "catalog", shop_id, system=system)

    return factory
