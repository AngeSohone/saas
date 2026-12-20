from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from gnango_kernel.permissions import Actor, Permission
from gnango_web.schemas import MoneyModel
from pydantic import BaseModel, ConfigDict, Field

from catalog.domain.model import MAX_IMAGES, Category, Product, Provider, Variant, VariantSpec
from catalog.domain.values import Unit


class VariantIn(BaseModel):
    sku: str | None = Field(default=None, max_length=64, description="Reference; generated when empty")
    barcode: str | None = Field(default=None, max_length=128, description="EAN/UPC (check digit verified)")
    qr_code: str | None = Field(
        default=None,
        max_length=512,
        description="QR code content on the item (supplier code, URL...). Labels encode the SKU if empty",
    )
    attributes: dict[str, str] = Field(default_factory=dict, examples=[{"taille": "M", "couleur": "bleu"}])
    title: str | None = Field(default=None, max_length=80, description="Shown to the customer when ordering")
    prices: list[MoneyModel] = Field(min_length=1)
    min_stock: int = Field(default=0, ge=0)
    active: bool = True

    def to_spec(self) -> VariantSpec:
        return VariantSpec(
            prices=[p.to_money() for p in self.prices],
            sku=self.sku,
            barcode=self.barcode,
            qr_code=self.qr_code,
            attributes=self.attributes,
            title=self.title,
            min_stock=self.min_stock,
            active=self.active,
        )


class ProductCreateIn(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "Wax 6 yards Vlisco",
                "category_id": None,
                "brand": "Vlisco",
                "variants": [
                    {"sku": "WAX-VL-001", "prices": [{"amount": 25000, "currency": "XOF"}], "min_stock": 5}
                ],
            }
        }
    )

    name: str = Field(min_length=1, max_length=160)
    variants: list[VariantIn] = Field(min_length=1)
    category_id: UUID | None = None
    brand: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=5000)
    unit: Unit = Unit.PIECE
    tax_rate: Decimal | None = Field(default=None, ge=0, le=100)
    discount: DiscountIn | None = None
    images: list[str] = Field(default_factory=list, max_length=MAX_IMAGES)
    provider_id: UUID | None = Field(default=None, description="Main (usual) provider of this product")
    published: bool = Field(default=True, description="Shown in the public catalogue")
    video: str | None = Field(default=None, max_length=512, description="URL from POST /products/videos")


class DiscountIn(BaseModel):
    percent: int = Field(ge=1, le=90, description="Price cut, in percent")
    label: str | None = Field(
        default=None, max_length=40, description="Shown to customers: Soldes d'hiver, Black Friday…"
    )
    starts_at: datetime | None = Field(default=None, description="The sale begins then (null: now)")
    ends_at: datetime | None = Field(default=None, description="The sale ends then (null: until removed)")


class DiscountOut(BaseModel):
    percent: int
    label: str | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None


class DiscountBulkIn(BaseModel):
    """Put a sale on many products at once (Black Friday on the whole shop); `discount: null` ends it."""

    product_ids: list[UUID] | None = Field(default=None, max_length=500)
    category_id: UUID | None = Field(default=None, description="Every product of this category")
    all_products: bool = Field(default=False, description="Every active product of the shop")
    discount: DiscountIn | None = None


class DiscountBulkOut(BaseModel):
    updated: int


class ProductPatchIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    category_id: UUID | None = None
    brand: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=5000)
    unit: Unit | None = None
    tax_rate: Decimal | None = Field(default=None, ge=0, le=100)
    discount: DiscountIn | None = Field(default=None, description="The sale; null ends it")
    images: list[str] | None = Field(default=None, max_length=MAX_IMAGES)
    video: str | None = Field(
        default=None, max_length=512, description="URL from POST /products/videos; null removes it"
    )
    active: bool | None = None
    published: bool | None = Field(default=None, description="Shown in the public catalogue")
    provider_id: UUID | None = Field(default=None, description="Main (usual) provider of this product")


class VariantOut(BaseModel):
    id: UUID
    sku: str
    barcode: str | None
    qr_code: str | None
    attributes: dict[str, str]
    title: str | None = None
    prices: list[MoneyModel]
    min_stock: int
    active: bool
    cost_price: MoneyModel | None = Field(default=None, description="Owners only")

    @classmethod
    def of(cls, v: Variant, show_cost: bool) -> VariantOut:
        return cls(
            id=v.id,
            sku=v.sku.value,
            barcode=v.barcode.value if v.barcode else None,
            qr_code=v.qr_code.value if v.qr_code else None,
            attributes=v.attributes,
            title=v.title,
            prices=[MoneyModel.of(p) for p in v.prices.values()],  # type: ignore[misc]
            min_stock=v.min_stock,
            active=v.active,
            cost_price=MoneyModel.of(v.cost_price) if show_cost else None,
        )


class ProductOut(BaseModel):
    id: UUID
    name: str
    category_id: UUID | None
    brand: str | None
    description: str | None
    unit: Unit
    tax_rate: Decimal | None
    discount: DiscountOut | None = None
    images: list[str]
    video: str | None = None
    active: bool
    published: bool = True
    provider_id: UUID | None
    version: int
    variants: list[VariantOut]

    @classmethod
    def of(cls, p: Product, actor: Actor) -> ProductOut:
        show_cost = actor.can(Permission.COST_READ)
        return cls(
            id=p.id,
            name=p.name,
            category_id=p.category_id,
            brand=p.brand,
            description=p.description,
            unit=p.unit,
            tax_rate=p.tax_rate,
            discount=DiscountOut(**p.discount) if p.discount else None,
            images=p.images,
            video=p.video,
            active=p.active,
            published=p.published,
            provider_id=p.provider_id,
            version=p.version,
            variants=[VariantOut.of(v, show_cost) for v in p.variants],
        )


class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    parent_id: UUID | None = None
    product_type: str | None = Field(
        default=None,
        description="clothing, shoes, food, beauty, electronics, home or other: sets the variant options",
    )


class CategoryPatchIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    product_type: str | None = Field(default=None, description="Unchanged when omitted")


class CategoryOut(BaseModel):
    id: UUID
    name: str
    parent_id: UUID | None
    product_type: str | None = None
    version: int

    @classmethod
    def of(cls, c: Category) -> CategoryOut:
        return cls(
            id=c.id, name=c.name, parent_id=c.parent_id, product_type=c.product_type, version=c.version
        )


class ProviderIn(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {"name": "Ets Diallo & Fils", "phone": "+221771234567", "lead_time_days": 5}
        }
    )

    name: str = Field(min_length=1, max_length=120)
    contact_name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=254)
    address: str | None = Field(default=None, max_length=300)
    payment_terms: str | None = Field(default=None, max_length=120)
    lead_time_days: int = Field(default=7, ge=0, le=365)
    notes: str | None = Field(default=None, max_length=1000)


class ProviderPatchIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    contact_name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=254)
    address: str | None = Field(default=None, max_length=300)
    payment_terms: str | None = Field(default=None, max_length=120)
    lead_time_days: int | None = Field(default=None, ge=0, le=365)
    notes: str | None = Field(default=None, max_length=1000)
    active: bool | None = None


class ProviderOut(ProviderIn):
    id: UUID
    active: bool
    version: int

    @classmethod
    def of(cls, p: Provider) -> ProviderOut:
        return cls(
            id=p.id,
            name=p.name,
            contact_name=p.contact_name,
            phone=p.phone,
            email=p.email,
            address=p.address,
            payment_terms=p.payment_terms,
            lead_time_days=p.lead_time_days,
            notes=p.notes,
            active=p.active,
            version=p.version,
        )


class PhotoOut(BaseModel):
    url: str


class VideoOut(BaseModel):
    url: str
    duration_seconds: float


class ImportRowOut(BaseModel):
    kind: str = Field(description="categories, providers or products")
    line: int = Field(description="Line in the file (the header is line 1)")
    name: str
    action: str = Field(description="create, update, skip or error")
    message: str = ""


class ImportOut(BaseModel):
    applied: bool = Field(description="True only when `apply` was asked and the file had no error")
    ok: bool = Field(description="No error and something to create or update")
    errors: int
    counts: dict[str, dict[str, int]] = Field(description="kind -> action -> rows")
    rows: list[ImportRowOut]
    mappings: dict[str, dict[str, str]] = Field(description="kind -> file header -> Gnango field, as used")
    unmapped: dict[str, list[str]] = Field(description="kind -> headers no field was found for (ignored)")
    opening_stock: int = Field(
        description="Variants whose initial stock and/or purchase price are sent to inventory (applied only "
        "to variants that never had a stock movement)"
    )
    fields: dict[str, list[str]] = Field(description="kind -> the fields a header can be mapped to")
