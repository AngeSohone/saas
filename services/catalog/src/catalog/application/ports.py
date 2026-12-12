from __future__ import annotations

from typing import Protocol, Self
from uuid import UUID

from catalog.domain.model import Category, Product, Provider, ShopSettings


class ProductRepository(Protocol):
    def get(self, product_id: UUID) -> Product | None: ...
    def add(self, product: Product) -> None: ...
    def save(self, product: Product) -> None: ...
    def by_variant(self, variant_id: UUID) -> Product | None: ...
    def by_code(self, code: str) -> Product | None:
        """Exact match on a variant's SKU (case-insensitive), barcode or QR code content."""
        ...

    def taken_skus(self, skus: set[str], exclude_product: UUID | None = None) -> set[str]: ...
    def taken_qr_codes(self, codes: set[str], exclude_product: UUID | None = None) -> set[str]: ...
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
        """Without `q`: ordered by id, paged with `after`. With `q`: full-text search (name, brand,
        description; prefixes, accents and small typos tolerated) plus SKU/barcode/QR matches, best first;
        `after` is ignored because ranked results are not keyset-pageable."""
        ...


class CategoryRepository(Protocol):
    def get(self, category_id: UUID) -> Category | None: ...
    def add(self, category: Category) -> None: ...
    def save(self, category: Category) -> None: ...
    def all(self) -> list[Category]: ...


class ProviderRepository(Protocol):
    def get(self, provider_id: UUID) -> Provider | None: ...
    def add(self, provider: Provider) -> None: ...
    def save(self, provider: Provider) -> None: ...
    def search(self, *, q: str | None, after: UUID | None, limit: int) -> list[Provider]: ...


class ShopSettingsRepository(Protocol):
    def get(self, shop_id: UUID) -> ShopSettings | None: ...
    def upsert(self, settings: ShopSettings) -> None: ...


class CatalogUnitOfWork(Protocol):
    products: ProductRepository
    categories: CategoryRepository
    providers: ProviderRepository
    shop_settings: ShopSettingsRepository

    def __enter__(self) -> Self: ...
    def __exit__(self, *exc: object) -> None: ...
    def commit(self) -> None: ...
    def inbox_seen(self, message_id: str, consumer: str) -> bool: ...
    def mark_inbox(self, message_id: str, consumer: str, message_type: str) -> None: ...


class UowFactory(Protocol):
    def __call__(self, shop_id: UUID | None = None, *, system: bool = False) -> CatalogUnitOfWork: ...


class ProductCache(Protocol):
    """Read-through cache of products (Redis in production); invalidated on every change."""

    def get(self, shop_id: UUID, product_id: UUID) -> Product | None: ...
    def put(self, product: Product) -> None: ...
    def evict(self, shop_id: UUID, product_id: UUID) -> None: ...


class NullProductCache:
    def get(self, shop_id: UUID, product_id: UUID) -> Product | None:
        return None

    def put(self, product: Product) -> None:
        return None

    def evict(self, shop_id: UUID, product_id: UUID) -> None:
        return None


class MediaStore(Protocol):
    """Where product photos live (a local volume in dev, S3-compatible storage in production)."""

    def put(self, key: str, data: bytes, content_type: str) -> str:
        """Store under `key` and return the public URL (social networks fetch it)."""
        ...


class PhotoNormalizer(Protocol):
    def __call__(self, data: bytes) -> bytes:
        """Any common image -> a clean JPEG (no EXIF/GPS, bounded size); raises InvalidImage."""
        ...
