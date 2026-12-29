"""Catalog use cases."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any
from uuid import UUID

from gnango_kernel.errors import AlreadyExists, DomainError, NotFound, VersionConflict
from gnango_kernel.money import Currency, Money
from gnango_kernel.permissions import Actor, Permission
from gnango_kernel.product_types import PRODUCT_TYPES, category_name

from catalog.application.limits import ensure_product_room
from catalog.application.ports import NullProductCache, ProductCache, UowFactory
from catalog.domain.model import Category, Product, Provider, ShopLimits, ShopSettings, VariantSpec
from catalog.domain.values import Barcode, Sku, Unit

MAX_PAGE = 200


def _check_version(aggregate: Any, expected: int) -> None:
    if aggregate.version != expected:
        raise VersionConflict(f"resource was modified (current version {aggregate.version})")


def _page_size(limit: int) -> int:
    return max(1, min(limit, MAX_PAGE))


# --- categories ------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class CreateCategory:
    uow: UowFactory

    def __call__(
        self, actor: Actor, *, name: str, parent_id: UUID | None = None, product_type: str | None = None
    ) -> Category:
        actor.require(Permission.CATALOG_WRITE)
        with self.uow(actor.shop_id) as uow:
            parent = uow.categories.get(parent_id) if parent_id else None
            if parent_id and parent is None:
                raise NotFound("parent category not found")
            existing = {(c.name.lower(), c.parent_id) for c in uow.categories.all()}
            category = Category.create(
                shop_id=actor.shop_id, name=name, parent=parent, product_type=product_type
            )
            if (category.name.lower(), category.parent_id) in existing:
                raise AlreadyExists(f"category '{category.name}' already exists")
            uow.categories.add(category)
            uow.commit()
        return category


@dataclass(frozen=True)
class RenameCategory:
    uow: UowFactory

    def __call__(
        self,
        actor: Actor,
        category_id: UUID,
        *,
        name: str,
        expected_version: int,
        product_type: str | None = None,
    ) -> Category:
        actor.require(Permission.CATALOG_WRITE)
        with self.uow(actor.shop_id) as uow:
            category = uow.categories.get(category_id)
            if category is None:
                raise NotFound("category not found")
            _check_version(category, expected_version)
            category.rename(name, product_type)
            uow.categories.save(category)
            uow.commit()
        return category


@dataclass(frozen=True)
class ListCategories:
    uow: UowFactory

    def __call__(self, actor: Actor) -> list[Category]:
        actor.require(Permission.CATALOG_READ)
        with self.uow(actor.shop_id) as uow:
            return sorted(uow.categories.all(), key=lambda c: (c.parent_id is not None, c.name.lower()))


# --- providers -------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class CreateProvider:
    uow: UowFactory

    def __call__(self, actor: Actor, *, name: str, **details: Any) -> Provider:
        actor.require(Permission.PROVIDERS_WRITE)
        provider = Provider.create(shop_id=actor.shop_id, name=name, **details)
        with self.uow(actor.shop_id) as uow:
            uow.providers.add(provider)
            uow.commit()
        return provider


@dataclass(frozen=True)
class UpdateProvider:
    uow: UowFactory

    def __call__(self, actor: Actor, provider_id: UUID, *, expected_version: int, **changes: Any) -> Provider:
        actor.require(Permission.PROVIDERS_WRITE)
        with self.uow(actor.shop_id) as uow:
            provider = uow.providers.get(provider_id)
            if provider is None:
                raise NotFound("provider not found")
            _check_version(provider, expected_version)
            provider.update(**changes)
            uow.providers.save(provider)
            uow.commit()
        return provider


@dataclass(frozen=True)
class GetProvider:
    uow: UowFactory

    def __call__(self, actor: Actor, provider_id: UUID) -> Provider:
        actor.require(Permission.PROVIDERS_READ)
        with self.uow(actor.shop_id) as uow:
            provider = uow.providers.get(provider_id)
        if provider is None:
            raise NotFound("provider not found")
        return provider


@dataclass(frozen=True)
class ListProviders:
    uow: UowFactory

    def __call__(
        self, actor: Actor, *, q: str | None = None, after: UUID | None = None, limit: int = 50
    ) -> list[Provider]:
        actor.require(Permission.PROVIDERS_READ)
        with self.uow(actor.shop_id) as uow:
            return uow.providers.search(q=q, after=after, limit=_page_size(limit))


# --- products --------------------------------------------------------------------------------------------
def _base_currency(uow: Any, shop_id: UUID) -> Currency | None:
    settings = uow.shop_settings.get(shop_id)
    return settings.currency if settings else None


def _check_provider(uow: Any, provider_id: UUID | None) -> None:
    if provider_id is None:
        return
    provider = uow.providers.get(provider_id)
    if provider is None:
        raise NotFound("provider not found")
    if not provider.active:
        raise DomainError(f"provider '{provider.name}' is inactive", code="PROVIDER_INACTIVE")


def _ensure_unique_skus(uow: Any, product: Product) -> None:
    taken = uow.products.taken_skus(product.skus(), exclude_product=product.id)
    if taken:
        raise AlreadyExists(
            f"references already used by another product: {sorted(taken)}", code="DUPLICATE_SKU"
        )
    qr_codes = product.qr_codes()
    taken_qr = uow.products.taken_qr_codes(qr_codes, exclude_product=product.id) if qr_codes else set()
    if taken_qr:
        raise AlreadyExists(
            f"QR codes already used by another product: {sorted(taken_qr)}", code="DUPLICATE_QR_CODE"
        )


@dataclass(frozen=True)
class CreateProduct:
    uow: UowFactory

    def __call__(
        self,
        actor: Actor,
        *,
        name: str,
        variants: list[VariantSpec],
        category_id: UUID | None = None,
        brand: str | None = None,
        description: str | None = None,
        unit: Unit = Unit.PIECE,
        tax_rate: Decimal | None = None,
        images: list[str] | None = None,
        provider_id: UUID | None = None,
        published: bool = True,
        video: str | None = None,
        discount: dict[str, Any] | None = None,
    ) -> Product:
        actor.require(Permission.CATALOG_WRITE)
        with self.uow(actor.shop_id) as uow:
            if category_id and uow.categories.get(category_id) is None:
                raise NotFound("category not found")
            _check_provider(uow, provider_id)
            product = Product.create(
                shop_id=actor.shop_id,
                name=name,
                variants=variants,
                base_currency=_base_currency(uow, actor.shop_id),
                category_id=category_id,
                brand=brand,
                description=description,
                unit=unit,
                tax_rate=tax_rate,
                images=images,
                provider_id=provider_id,
                published=published,
                video=video,
                discount=discount,
            )
            _ensure_unique_skus(uow, product)
            ensure_product_room(uow, actor.shop_id, 1 if product.active else 0)
            uow.products.add(product)
            uow.commit()
        return product


@dataclass(frozen=True)
class GetProduct:
    uow: UowFactory
    cache: ProductCache = field(default_factory=NullProductCache)

    def __call__(self, actor: Actor, product_id: UUID) -> Product:
        actor.require(Permission.CATALOG_READ)
        if (cached := self.cache.get(actor.shop_id, product_id)) is not None:
            return cached
        with self.uow(actor.shop_id) as uow:
            product = uow.products.get(product_id)
        if product is None:
            raise NotFound("product not found")
        self.cache.put(product)
        return product


@dataclass(frozen=True)
class ListProducts:
    uow: UowFactory

    def __call__(
        self,
        actor: Actor,
        *,
        q: str | None = None,
        category_id: UUID | None = None,
        provider_id: UUID | None = None,
        active: bool | None = True,
        after: UUID | None = None,
        limit: int = 50,
    ) -> list[Product]:
        actor.require(Permission.CATALOG_READ)
        with self.uow(actor.shop_id) as uow:
            return uow.products.search(
                q=q,
                category_id=category_id,
                provider_id=provider_id,
                active=active,
                after=after,
                limit=_page_size(limit),
            )


@dataclass(frozen=True)
class LookupProduct:
    """POS scanning: find a product by reference, barcode or QR code."""

    uow: UowFactory

    def __call__(self, actor: Actor, code: str) -> Product:
        actor.require(Permission.CATALOG_READ)
        code = (code or "").strip()
        with self.uow(actor.shop_id) as uow:
            product = uow.products.by_code(code)
        if product is None:
            raise NotFound(f"no product with reference, barcode or QR code {code!r}")
        return product


@dataclass(frozen=True)
class _ProductChange:
    uow: UowFactory
    cache: ProductCache = field(default_factory=NullProductCache)

    def _change(self, actor: Actor, product_id: UUID, expected_version: int, apply: Any) -> Any:
        actor.require(Permission.CATALOG_WRITE)
        with self.uow(actor.shop_id) as uow:
            product = uow.products.get(product_id)
            if product is None:
                raise NotFound("product not found")
            _check_version(product, expected_version)
            result = apply(uow, product, _base_currency(uow, actor.shop_id))
            _ensure_unique_skus(uow, product)
            uow.products.save(product)
            uow.commit()
        self.cache.evict(actor.shop_id, product_id)
        return result


@dataclass(frozen=True)
class UpdateProduct(_ProductChange):
    def __call__(self, actor: Actor, product_id: UUID, *, expected_version: int, **changes: Any) -> Product:
        def apply(uow: Any, product: Product, currency: Currency | None) -> Product:
            if changes.get("category_id") and uow.categories.get(changes["category_id"]) is None:
                raise NotFound("category not found")
            _check_provider(uow, changes.get("provider_id"))
            if changes.get("active") and not product.active:  # taken out of the archive
                ensure_product_room(uow, actor.shop_id, 1)
            product.update(base_currency=currency, **changes)
            return product

        return self._change(actor, product_id, expected_version, apply)


@dataclass(frozen=True)
class SetDiscounts:
    """A sale on many products at once: the chosen ones, a category, or the whole shop. `discount=None` ends
    it. Each product follows the usual path (version, `catalog.product.updated.v1`), so sales sees it."""

    uow: UowFactory
    cache: ProductCache = field(default_factory=NullProductCache)

    def __call__(
        self,
        actor: Actor,
        *,
        product_ids: list[UUID] | None,
        category_id: UUID | None,
        all_products: bool,
        discount: dict[str, Any] | None,
    ) -> int:
        actor.require(Permission.CATALOG_WRITE)
        if not (product_ids or category_id or all_products):
            raise DomainError("choose products, a category, or the whole shop", code="NOTHING_SELECTED")
        changed: list[UUID] = []
        with self.uow(actor.shop_id) as uow:
            if product_ids:
                found = [p for pid in product_ids if (p := uow.products.get(pid)) is not None]
            else:
                found = []
                after: UUID | None = None
                while True:
                    page = uow.products.search(
                        q=None, category_id=category_id, active=True, after=after, limit=200
                    )
                    found += page
                    if len(page) < 200:
                        break
                    after = page[-1].id
            for product in found:
                if not product.active:
                    continue
                product.update(discount=discount)
                uow.products.save(product)
                changed.append(product.id)
            uow.commit()
        for pid in changed:
            self.cache.evict(actor.shop_id, pid)
        return len(changed)


@dataclass(frozen=True)
class AddVariant(_ProductChange):
    def __call__(
        self, actor: Actor, product_id: UUID, spec: VariantSpec, *, expected_version: int
    ) -> Product:
        def apply(_uow: Any, product: Product, currency: Currency | None) -> Product:
            product.add_variant(spec, currency)
            return product

        return self._change(actor, product_id, expected_version, apply)


@dataclass(frozen=True)
class UpdateVariant(_ProductChange):
    def __call__(
        self, actor: Actor, product_id: UUID, variant_id: UUID, spec: VariantSpec, *, expected_version: int
    ) -> Product:
        def apply(_uow: Any, product: Product, currency: Currency | None) -> Product:
            product.update_variant(variant_id, spec, currency)
            return product

        return self._change(actor, product_id, expected_version, apply)


@dataclass(frozen=True)
class ArchiveProduct(_ProductChange):
    def __call__(self, actor: Actor, product_id: UUID, *, expected_version: int) -> Product:
        def apply(_uow: Any, product: Product, _currency: Currency | None) -> Product:
            product.archive()
            return product

        return self._change(actor, product_id, expected_version, apply)


# --- event handlers (RabbitMQ consumers) -----------------------------------------------------------------
CONSUMER = "catalog"


@dataclass(frozen=True)
class OnShopChanged:
    """account.shop.created.v1 / account.shop.updated.v1 -> shop settings projection."""

    uow: UowFactory

    def __call__(self, envelope: dict[str, Any]) -> None:
        shop_id = UUID(envelope["shopid"])
        data = envelope["data"]
        with self.uow(shop_id) as uow:
            if uow.inbox_seen(envelope["id"], CONSUMER):
                return
            uow.shop_settings.upsert(
                ShopSettings(shop_id, Currency(data["currency"]), Decimal(data["tax_rate"]))
            )
            self._ensure_categories(uow, shop_id, data)
            uow.mark_inbox(envelope["id"], CONSUMER, envelope["type"])
            uow.commit()

    @staticmethod
    def _ensure_categories(uow: Any, shop_id: UUID, data: dict[str, Any]) -> None:
        """One category per product type picked for the shop (never duplicated, never removed)."""
        types = [t for t in data.get("product_types") or [] if t in PRODUCT_TYPES]
        if not types:
            return
        language = (data.get("languages") or ["fr"])[0]
        categories = uow.categories.all()
        for product_type in types:
            if any(c.product_type == product_type for c in categories):
                continue
            name = category_name(product_type, language)
            same_name = next(
                (c for c in categories if c.parent_id is None and c.name.lower() == name.lower()), None
            )
            if same_name is not None:  # the owner already made it: just give it the type
                same_name.rename(same_name.name, product_type)
                uow.categories.save(same_name)
                continue
            category = Category.create(shop_id=shop_id, name=name, product_type=product_type)
            uow.categories.add(category)
            categories.append(category)


@dataclass(frozen=True)
class OnSubscriptionChanged:
    """account.subscription.changed.v1 -> the shop's plan limits (products, storage)."""

    uow: UowFactory

    def __call__(self, envelope: dict[str, Any]) -> None:
        shop_id = UUID(envelope["shopid"])
        data = envelope["data"]
        version = int(envelope.get("aggregateversion") or 0)
        with self.uow(shop_id) as uow:
            if uow.inbox_seen(envelope["id"], CONSUMER):
                return
            current = uow.shop_limits.get(shop_id)
            if current is None or version == 0 or version > current.version:  # an older event comes late
                uow.shop_limits.upsert(
                    ShopLimits(shop_id, data.get("max_products"), data.get("max_storage_mb"), version)
                )
            uow.mark_inbox(envelope["id"], CONSUMER, envelope["type"])
            uow.commit()


@dataclass(frozen=True)
class OnStockChanged:
    """inventory.stock.changed.v1 -> cost price projection on the variant."""

    uow: UowFactory
    cache: ProductCache = field(default_factory=NullProductCache)

    def __call__(self, envelope: dict[str, Any]) -> None:
        shop_id = UUID(envelope["shopid"])
        data = envelope["data"]
        cost = data.get("avg_cost")
        with self.uow(shop_id) as uow:
            if uow.inbox_seen(envelope["id"], CONSUMER):
                return
            product = uow.products.by_variant(UUID(data["variant_id"])) if cost else None
            changed = bool(
                product
                and product.record_cost(
                    UUID(data["variant_id"]), Money(int(cost["amount"]), Currency(cost["currency"]))
                )
            )
            if product and changed:
                uow.products.save(product)
            uow.mark_inbox(envelope["id"], CONSUMER, envelope["type"])
            uow.commit()
        if product and changed:
            self.cache.evict(shop_id, product.id)


__all__ = [
    "AddVariant",
    "ArchiveProduct",
    "Barcode",
    "CreateCategory",
    "CreateProduct",
    "CreateProvider",
    "GetProduct",
    "GetProvider",
    "ListCategories",
    "ListProducts",
    "ListProviders",
    "LookupProduct",
    "OnShopChanged",
    "OnStockChanged",
    "RenameCategory",
    "Sku",
    "UpdateProduct",
    "UpdateProvider",
    "UpdateVariant",
]


@dataclass(frozen=True)
class RepublishProducts:
    """Operations: emit catalog.product.updated.v1 for every product of a shop, so consumers (inventory)
    rebuild their projections. Consumers are idempotent, so running it twice is harmless."""

    uow: UowFactory
    batch: int = 200
    cache: ProductCache = field(default_factory=NullProductCache)  # versions change: evict

    def __call__(self, shop_id: UUID) -> int:
        with self.uow(shop_id) as uow:  # the categories first: consumers name products' categories
            for category in uow.categories.all():
                category.republish()
                uow.categories.save(category)
            uow.commit()
        count, after = 0, None
        while True:
            with self.uow(shop_id) as uow:
                products = uow.products.search(
                    q=None, category_id=None, active=None, after=after, limit=self.batch
                )
                for product in products:
                    product.republish()
                    uow.products.save(product)
                uow.commit()
            for product in products:
                self.cache.evict(shop_id, product.id)
            count += len(products)
            if len(products) < self.batch:
                return count
            after = products[-1].id
