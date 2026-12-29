"""Catalog aggregates: Product (with variants), Category, Provider."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from gnango_kernel.errors import AlreadyExists, DomainError, NotFound
from gnango_kernel.events import AggregateRoot
from gnango_kernel.ids import new_id
from gnango_kernel.money import Currency, Money
from gnango_kernel.product_types import clean_product_types

from catalog.domain.events import (
    CategoryUpserted,
    ProductArchived,
    ProductCreated,
    ProductUpdated,
    ProviderCreated,
    ProviderUpdated,
)
from catalog.domain.values import Barcode, QrCode, Sku, Unit

MAX_IMAGES = 4  # per product: the main photo + 3 (social catalogs, payment page)


class InvalidImage(DomainError):
    code = "INVALID_IMAGE"


MAX_VARIANTS = 200


def _text(value: str | None, field_name: str, max_len: int, *, required: bool = False) -> str | None:
    cleaned = " ".join((value or "").split()) or None
    if required and not cleaned:
        raise DomainError(f"{field_name} is required", code="REQUIRED", field=field_name)
    if cleaned and len(cleaned) > max_len:
        raise DomainError(
            f"{field_name} must be at most {max_len} characters", code="TOO_LONG", field=field_name
        )
    return cleaned


def check_discount(raw: dict[str, Any]) -> dict[str, Any]:
    """A sale on a product: a percentage (1-90), a name shown to customers, and optional start and end
    (ISO datetimes). Outside its dates the discount simply does not apply: nothing to switch on or off."""
    try:
        percent = int(raw["percent"])
    except (KeyError, TypeError, ValueError):
        raise DomainError("give the discount in percent", code="INVALID_DISCOUNT") from None
    if not 1 <= percent <= 90:
        raise DomainError("a discount is between 1 and 90 %", code="INVALID_DISCOUNT")
    label = _text(raw.get("label"), "label", 40) or None
    dates: dict[str, str | None] = {}
    for key in ("starts_at", "ends_at"):
        value = raw.get(key)
        if value in (None, ""):
            dates[key] = None
            continue
        try:
            parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
        except ValueError:
            raise DomainError(f"{key} is not a date", code="INVALID_DISCOUNT") from None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        dates[key] = parsed.isoformat()
    if dates["starts_at"] and dates["ends_at"] and dates["ends_at"] <= dates["starts_at"]:
        raise DomainError("the sale must end after it starts", code="INVALID_DISCOUNT")
    return {"percent": percent, "label": label, **dates}


# ---------------------------------------------------------------------------------------------------------
def _product_type(value: str | None) -> str | None:
    if value is None or not value.strip():
        return None
    try:
        return clean_product_types([value])[0]
    except ValueError as exc:
        raise DomainError(str(exc), code="INVALID_PRODUCT_TYPE") from exc


@dataclass(eq=False)
class Category(AggregateRoot):
    id: UUID
    shop_id: UUID
    name: str
    parent_id: UUID | None = None
    # what the category holds (clothing, shoes…): the product form offers the variant options that fit it
    product_type: str | None = None
    version: int = 1

    @classmethod
    def create(
        cls, *, shop_id: UUID, name: str, parent: Category | None = None, product_type: str | None = None
    ) -> Category:
        if parent is not None:
            if parent.shop_id != shop_id:
                raise NotFound("parent category not found")
            if parent.parent_id is not None:
                raise DomainError("categories have at most two levels", code="CATEGORY_TOO_DEEP")
        category = cls(
            id=new_id(),
            shop_id=shop_id,
            name=_text(name, "name", 80, required=True) or "",
            parent_id=parent.id if parent else None,
            product_type=_product_type(product_type),
        )
        category.republish(version=1)
        return category

    def rename(self, name: str, product_type: str | None = None) -> None:
        self.name = _text(name, "name", 80, required=True) or ""
        if product_type is not None:
            self.product_type = _product_type(product_type)
        self.republish()

    def republish(self, version: int | None = None) -> None:
        """Announce the category as it is (catalog.category.upserted.v1)."""
        self.record(
            CategoryUpserted(
                shop_id=self.shop_id,
                aggregate_id=self.id,
                aggregate_version=version or self.version + 1,
                name=self.name,
                parent_id=self.parent_id,
            )
        )


# ---------------------------------------------------------------------------------------------------------
@dataclass(eq=False)
class Provider(AggregateRoot):
    id: UUID
    shop_id: UUID
    name: str
    contact_name: str | None = None
    phone: str | None = None
    email: str | None = None
    address: str | None = None
    payment_terms: str | None = None
    lead_time_days: int = 7
    notes: str | None = None
    active: bool = True
    version: int = 1

    @classmethod
    def create(cls, *, shop_id: UUID, name: str, **details: Any) -> Provider:
        provider = cls(id=new_id(), shop_id=shop_id, name="")
        provider._apply(name=name, **details)
        provider.record(
            ProviderCreated(
                shop_id=shop_id,
                aggregate_id=provider.id,
                name=provider.name,
                lead_time_days=provider.lead_time_days,
            )
        )
        return provider

    def update(self, **changes: Any) -> None:
        self._apply(**changes)
        self.record(
            ProviderUpdated(
                shop_id=self.shop_id,
                aggregate_id=self.id,
                aggregate_version=self.version + 1,
                name=self.name,
                lead_time_days=self.lead_time_days,
                active=self.active,
            )
        )

    def _apply(self, **changes: Any) -> None:
        limits = {
            "name": 120,
            "contact_name": 120,
            "phone": 32,
            "email": 254,
            "address": 300,
            "payment_terms": 120,
            "notes": 1000,
        }
        for key, value in changes.items():
            if key in limits:
                setattr(self, key, _text(value, key, limits[key], required=key == "name"))
            elif key == "lead_time_days":
                if not 0 <= int(value) <= 365:
                    raise DomainError("lead time must be 0-365 days", code="INVALID_LEAD_TIME")
                self.lead_time_days = int(value)
            elif key == "active":
                self.active = bool(value)
            else:
                raise DomainError(f"unknown provider field {key}", code="UNKNOWN_FIELD")


# ---------------------------------------------------------------------------------------------------------
@dataclass
class Variant:
    id: UUID
    sku: Sku
    prices: dict[Currency, Money]
    attributes: dict[str, str] = field(default_factory=dict)
    barcode: Barcode | None = None
    qr_code: QrCode | None = None
    min_stock: int = 0
    active: bool = True
    cost_price: Money | None = None  # projection maintained from inventory events
    title: str | None = None  # what the customer reads when choosing (else the attributes are shown)

    def snapshot(self) -> dict[str, Any]:
        return {
            "variant_id": str(self.id),
            "sku": self.sku.value,
            "barcode": self.barcode.value if self.barcode else None,
            "qr_code": self.qr_code.value if self.qr_code else None,
            "attributes": dict(self.attributes),
            "title": self.title,
            "prices": [p.as_dict() for p in self.prices.values()],
            "min_stock": self.min_stock,
            "active": self.active,
        }


@dataclass(frozen=True)
class VariantSpec:
    prices: list[Money]
    sku: str | None = None
    barcode: str | None = None
    attributes: dict[str, str] = field(default_factory=dict)
    min_stock: int = 0
    active: bool = True
    qr_code: str | None = None
    title: str | None = None


def _build_variant(spec: VariantSpec, product_name: str, variant_id: UUID | None = None) -> Variant:
    if not spec.prices:
        raise DomainError("a variant needs at least one sale price", code="PRICE_REQUIRED")
    prices: dict[Currency, Money] = {}
    for price in spec.prices:
        if price.is_negative():
            raise DomainError("prices cannot be negative", code="NEGATIVE_PRICE")
        if price.currency in prices:
            raise DomainError(f"two prices in {price.currency}", code="DUPLICATE_PRICE")
        prices[price.currency] = price
    if spec.min_stock < 0:
        raise DomainError("minimum stock cannot be negative", code="INVALID_MIN_STOCK")
    attributes = {
        (_text(k, "attribute", 40, required=True) or "").lower(): _text(v, "attribute value", 80) or ""
        for k, v in spec.attributes.items()
    }
    return Variant(
        id=variant_id or new_id(),
        sku=Sku(spec.sku) if spec.sku else Sku.generate(product_name),
        prices=prices,
        attributes=attributes,
        barcode=Barcode(spec.barcode) if spec.barcode else None,
        qr_code=QrCode(spec.qr_code) if spec.qr_code else None,
        min_stock=spec.min_stock,
        active=spec.active,
        title=_text(spec.title, "title", 80),
    )


@dataclass(eq=False)
class Product(AggregateRoot):
    id: UUID
    shop_id: UUID
    name: str
    variants: list[Variant]
    category_id: UUID | None = None
    brand: str | None = None
    description: str | None = None
    unit: Unit = Unit.PIECE
    tax_rate: Decimal | None = None  # None: shop default
    #: {percent, label, starts_at, ends_at}: a sale (Soldes d'hiver, Black Friday…); None: no sale
    discount: dict[str, Any] | None = None
    images: list[str] = field(default_factory=list)
    video: str | None = None  # one short clip (15 s at most), uploaded with POST /products/videos
    active: bool = True
    published: bool = True  # shown in the public catalogue (the payment link works either way)
    provider_id: UUID | None = None  # main (usual) provider; supply history lives in inventory
    version: int = 1

    @classmethod
    def create(
        cls,
        *,
        shop_id: UUID,
        name: str,
        variants: list[VariantSpec],
        base_currency: Currency | None = None,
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
        clean_name = _text(name, "name", 160, required=True) or ""
        if not variants:
            raise DomainError("a product needs at least one variant", code="VARIANT_REQUIRED")
        if len(variants) > MAX_VARIANTS:
            raise DomainError(f"at most {MAX_VARIANTS} variants", code="TOO_MANY_VARIANTS")
        product = cls(
            id=new_id(),
            shop_id=shop_id,
            name=clean_name,
            variants=[_build_variant(v, clean_name) for v in variants],
            published=published,
        )
        product._set_details(
            category_id=category_id,
            brand=brand,
            description=description,
            unit=unit,
            tax_rate=tax_rate,
            images=images or [],
            provider_id=provider_id,
            video=video,
            discount=discount,
        )
        product._check_variants(base_currency)
        product.record(
            ProductCreated(
                shop_id=shop_id,
                aggregate_id=product.id,
                name=product.name,
                category_id=product.category_id,
                brand=product.brand,
                unit=product.unit.value,
                images=product.images,
                video=product.video,
                variants=[v.snapshot() for v in product.variants],
                provider_id=product.provider_id,
                tax_rate=product.tax_rate,
                discount=product.discount,
                published=product.published,
            )
        )
        return product

    # -- queries --------------------------------------------------------------------------------------------
    def variant(self, variant_id: UUID) -> Variant:
        found = next((v for v in self.variants if v.id == variant_id), None)
        if found is None:
            raise NotFound("variant not found")
        return found

    def skus(self) -> set[str]:
        return {v.sku.value for v in self.variants}

    def qr_codes(self) -> set[str]:
        return {v.qr_code.value for v in self.variants if v.qr_code}

    # -- commands -------------------------------------------------------------------------------------------
    def update(self, *, base_currency: Currency | None = None, **changes: Any) -> None:
        if "name" in changes:
            self.name = _text(changes.pop("name"), "name", 160, required=True) or ""
        self._set_details(**changes)
        self._check_variants(base_currency)
        self._record_updated()

    def add_variant(self, spec: VariantSpec, base_currency: Currency | None = None) -> Variant:
        if len(self.variants) >= MAX_VARIANTS:
            raise DomainError(f"at most {MAX_VARIANTS} variants", code="TOO_MANY_VARIANTS")
        variant = _build_variant(spec, self.name)
        self.variants.append(variant)
        self._check_variants(base_currency)
        self._record_updated()
        return variant

    def update_variant(
        self, variant_id: UUID, spec: VariantSpec, base_currency: Currency | None = None
    ) -> Variant:
        current = self.variant(variant_id)
        replacement = _build_variant(spec, self.name, variant_id=variant_id)
        replacement.cost_price = current.cost_price
        if not spec.sku:
            replacement.sku = current.sku
        self.variants[self.variants.index(current)] = replacement
        self._check_variants(base_currency)
        self._record_updated()
        return replacement

    def archive(self) -> None:
        self.active = False
        self.record(
            ProductArchived(
                shop_id=self.shop_id,
                aggregate_id=self.id,
                aggregate_version=self.version + 1,
                variant_ids=[v.id for v in self.variants],
            )
        )

    def record_cost(self, variant_id: UUID, cost: Money) -> bool:
        """Projection of the weighted-average cost computed by inventory. Returns True if it changed."""
        variant = self.variant(variant_id)
        if variant.cost_price == cost:
            return False
        variant.cost_price = cost
        return True

    # -- internals ------------------------------------------------------------------------------------------
    def _set_details(self, **changes: Any) -> None:
        for key, value in changes.items():
            if key == "category_id":
                self.category_id = value
            elif key == "provider_id":
                self.provider_id = value
            elif key == "brand":
                self.brand = _text(value, "brand", 80)
            elif key == "description":
                self.description = _text(value, "description", 5000)
            elif key == "unit":
                self.unit = Unit(value)
            elif key == "discount":
                self.discount = None if value is None else check_discount(value)
            elif key == "tax_rate":
                if value is not None and not Decimal(0) <= Decimal(value) <= Decimal(100):
                    raise DomainError("tax rate must be between 0 and 100", code="INVALID_TAX_RATE")
                self.tax_rate = None if value is None else Decimal(value).quantize(Decimal("0.01"))
            elif key == "images":
                if len(value) > MAX_IMAGES:
                    raise DomainError(f"at most {MAX_IMAGES} images", code="TOO_MANY_IMAGES")
                self.images = list(value)
            elif key == "video":
                if value is not None and not (
                    isinstance(value, str)
                    and 0 < len(value) <= 512
                    and value.startswith(("http://", "https://"))
                ):
                    raise DomainError("video must be the URL of an uploaded video", code="INVALID_VIDEO")
                self.video = value
            elif key == "active":
                self.active = bool(value)
            elif key == "published":
                self.published = bool(value)
            else:
                raise DomainError(f"unknown product field {key}", code="UNKNOWN_FIELD")

    def _check_variants(self, base_currency: Currency | None) -> None:
        skus = [v.sku.value for v in self.variants]
        if len(skus) != len(set(skus)):
            raise AlreadyExists("two variants have the same reference", code="DUPLICATE_SKU")
        qr_codes = [v.qr_code.value for v in self.variants if v.qr_code]
        if len(qr_codes) != len(set(qr_codes)):
            raise AlreadyExists("two variants have the same QR code", code="DUPLICATE_QR_CODE")
        if base_currency is not None:
            missing = [v.sku.value for v in self.variants if base_currency not in v.prices]
            if missing:
                raise DomainError(
                    f"variants {missing} need a price in the shop currency {base_currency}",
                    code="BASE_CURRENCY_PRICE_REQUIRED",
                )

    def republish(self) -> None:
        """Announce the product as it is (catalog.product.updated.v1): consumers rebuild projections."""
        self._record_updated()

    def _record_updated(self) -> None:
        self.record(
            ProductUpdated(
                shop_id=self.shop_id,
                aggregate_id=self.id,
                aggregate_version=self.version + 1,
                name=self.name,
                category_id=self.category_id,
                brand=self.brand,
                unit=self.unit.value,
                images=self.images,
                video=self.video,
                active=self.active,
                published=self.published,
                variants=[v.snapshot() for v in self.variants],
                provider_id=self.provider_id,
                tax_rate=self.tax_rate,
                discount=self.discount,
            )
        )


# ---------------------------------------------------------------------------------------------------------
class ProductLimitReached(DomainError):
    code = "PRODUCT_LIMIT_REACHED"


class StorageLimitReached(DomainError):
    code = "STORAGE_LIMIT_REACHED"


@dataclass
class ShopLimits:
    """Projection of the shop's plan limits (account.subscription.changed.v1). None: unlimited."""

    shop_id: UUID
    max_products: int | None = None
    max_storage_mb: int | None = None
    version: int = 0  # aggregateversion of the last event applied

    def check_products(self, active: int, adding: int) -> None:
        if self.max_products is not None and adding > 0 and active + adding > self.max_products:
            raise ProductLimitReached(
                f"the plan allows {self.max_products} active products; archive some or change plan",
                limit=self.max_products,
                active=active,
            )

    def check_storage(self, used_bytes: int, adding_bytes: int) -> None:
        if self.max_storage_mb is None:
            return
        allowed = self.max_storage_mb * 1024 * 1024
        if used_bytes + adding_bytes > allowed:
            raise StorageLimitReached(
                f"the plan allows {self.max_storage_mb} MB of photos and videos; remove some from products "
                "or change plan",
                limit_mb=self.max_storage_mb,
                used_mb=round(used_bytes / (1024 * 1024), 1),
            )


@dataclass
class ShopSettings:
    """Projection of account-service shop data that catalog rules need."""

    shop_id: UUID
    currency: Currency
    tax_rate: Decimal
