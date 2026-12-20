from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any
from uuid import UUID

from gnango_kernel.events import DomainEvent


@dataclass(frozen=True, kw_only=True)
class CategoryUpserted(DomainEvent):
    """A category was created or renamed: consumers that show categories (sales) keep their names."""

    TYPE = "catalog.category.upserted.v1"
    name: str
    parent_id: UUID | None = None


@dataclass(frozen=True, kw_only=True)
class ProductCreated(DomainEvent):
    TYPE = "catalog.product.created.v1"
    name: str
    category_id: UUID | None
    brand: str | None
    unit: str
    images: list[str]
    variants: list[dict[str, Any]] = field(default_factory=list)
    provider_id: UUID | None = None  # main provider (additive field: still v1)
    tax_rate: Decimal | None = None  # the product's own VAT (%); null: the shop's rate (additive: still v1)
    published: bool = True  # shown in the public catalogue (additive: still v1)
    video: str | None = None  # the product's clip, when it is given at creation (additive: still v1)
    discount: dict[str, Any] | None = None  # the sale on this product (additive: still v1)


@dataclass(frozen=True, kw_only=True)
class ProductUpdated(DomainEvent):
    TYPE = "catalog.product.updated.v1"
    name: str
    category_id: UUID | None
    brand: str | None
    unit: str
    images: list[str]
    active: bool
    video: str | None = None  # additive field (still v1): the product's clip
    published: bool = True  # additive field (still v1): shown in the public catalogue
    variants: list[dict[str, Any]] = field(default_factory=list)
    provider_id: UUID | None = None
    tax_rate: Decimal | None = None
    discount: dict[str, Any] | None = None  # additive field (still v1)


@dataclass(frozen=True, kw_only=True)
class ProductOpeningStock(DomainEvent):
    """Stock on hand and purchase cost declared by an import. Inventory applies it to variants that never
    had a stock movement (so importing a file again never adds the stock twice)."""

    TYPE = "catalog.product.opening-stock.v1"
    lines: list[dict[str, Any]] = field(default_factory=list)  # variant_id, quantity (or null), unit_cost


@dataclass(frozen=True, kw_only=True)
class ProductArchived(DomainEvent):
    TYPE = "catalog.product.archived.v1"
    variant_ids: list[UUID]


@dataclass(frozen=True, kw_only=True)
class ProviderCreated(DomainEvent):
    TYPE = "catalog.provider.created.v1"
    name: str
    lead_time_days: int


@dataclass(frozen=True, kw_only=True)
class ProviderUpdated(DomainEvent):
    TYPE = "catalog.provider.updated.v1"
    name: str
    lead_time_days: int
    active: bool
