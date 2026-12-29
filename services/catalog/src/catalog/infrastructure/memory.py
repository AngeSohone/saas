from __future__ import annotations

import copy
import re
import unicodedata
from typing import Any
from uuid import UUID

from gnango_db.uow import InMemoryUnitOfWork, TrackingRepository
from gnango_kernel.errors import VersionConflict

from catalog.domain.model import Category, Product, Provider, ShopLimits, ShopSettings


def _fold(text: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(ch))


def text_matches(q: str, *fields: str | None) -> bool:
    """In-memory stand-in for the PostgreSQL search: every word of `q` prefixes a word of the fields,
    ignoring case and accents (no typo tolerance here)."""
    words = re.findall(r"\w+", _fold(" ".join(f for f in fields if f)))
    return all(any(w.startswith(t) for w in words) for t in re.findall(r"\w+", _fold(q)))


class _Repo(TrackingRepository):
    def __init__(self, store: dict[UUID, Any]) -> None:
        super().__init__()
        self._d = store

    def get(self, item_id: UUID) -> Any:
        item = self._d.get(item_id)
        return self._track(copy.deepcopy(item)) if item else None

    def add(self, item: Any) -> None:
        self._d[item.id] = copy.deepcopy(item)
        self._track(item)

    def save(self, item: Any) -> None:
        current = self._d.get(item.id)
        if current is None or current.version != item.version:
            raise VersionConflict("stale aggregate")
        item.version += 1
        self._d[item.id] = copy.deepcopy(item)
        self._track(item)


def _page(items: list[Any], after: UUID | None, limit: int) -> list[Any]:
    items = sorted(items, key=lambda i: i.id)
    if after:
        items = [i for i in items if i.id > after]
    return [copy.deepcopy(i) for i in items[:limit]]


class InMemoryProductRepository(_Repo):
    def by_variant(self, variant_id: UUID) -> Product | None:
        found = next((p for p in self._d.values() if any(v.id == variant_id for v in p.variants)), None)
        return self._track(copy.deepcopy(found)) if found else None

    def by_code(self, code: str) -> Product | None:
        upper = code.upper()
        found = next(
            (
                p
                for p in self._d.values()
                if any(
                    v.sku.value == upper
                    or (v.barcode and v.barcode.value == code)
                    or (v.qr_code and v.qr_code.value == code)
                    for v in p.variants
                )
            ),
            None,
        )
        return copy.deepcopy(found) if found else None

    def taken_skus(self, skus: set[str], exclude_product: UUID | None = None) -> set[str]:
        return {v.sku.value for p in self._d.values() if p.id != exclude_product for v in p.variants} & skus

    def taken_qr_codes(self, codes: set[str], exclude_product: UUID | None = None) -> set[str]:
        used = {
            v.qr_code.value
            for p in self._d.values()
            if p.id != exclude_product
            for v in p.variants
            if v.qr_code
        }
        return used & codes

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
        def match(p: Product) -> bool:
            if active is not None and p.active != active:
                return False
            if category_id and p.category_id != category_id:
                return False
            if provider_id and p.provider_id != provider_id:
                return False
            if q:
                code = q.strip()
                return text_matches(q, p.name, p.brand, p.description) or any(
                    v.sku.value.startswith(code.upper())
                    or (v.barcode and v.barcode.value == code)
                    or (v.qr_code and v.qr_code.value == code)
                    for v in p.variants
                )
            return True

        return _page([p for p in self._d.values() if match(p)], None if q else after, limit)

    def count_active(self, ids: set[UUID] | None = None) -> int:
        return sum(1 for p in self._d.values() if p.active and (ids is None or p.id in ids))

    def media_urls(self) -> set[str]:
        return {u for p in self._d.values() for u in [*p.images, *([p.video] if p.video else [])]}


class InMemoryCategoryRepository(_Repo):
    def all(self) -> list[Category]:
        return [copy.deepcopy(c) for c in self._d.values()]


class InMemoryProviderRepository(_Repo):
    def search(self, *, q: str | None, after: UUID | None, limit: int) -> list[Provider]:
        items = [
            p for p in self._d.values() if not q or text_matches(q, p.name, p.contact_name, p.phone, p.email)
        ]
        return _page(items, after, limit)


class InMemoryShopSettingsRepository:
    def __init__(self, store: dict[UUID, ShopSettings]) -> None:
        self._d = store
        self.seen: list[Any] = []

    def get(self, shop_id: UUID) -> ShopSettings | None:
        return self._d.get(shop_id)

    def upsert(self, settings: ShopSettings) -> None:
        self._d[settings.shop_id] = settings


class InMemoryShopLimitsRepository:
    def __init__(self, store: dict[UUID, ShopLimits]) -> None:
        self._d = store

    def get(self, shop_id: UUID) -> ShopLimits | None:
        return copy.deepcopy(self._d.get(shop_id))

    def upsert(self, limits: ShopLimits) -> None:
        self._d[limits.shop_id] = copy.deepcopy(limits)


class InMemoryCatalogUow(InMemoryUnitOfWork):
    """Single shared store; each shop's data is separated by the shop-scoped factory call in tests."""

    def __init__(self) -> None:
        super().__init__()
        self._stores: dict[UUID | None, tuple[dict, dict, dict]] = {}
        self._settings: dict[UUID, ShopSettings] = {}
        self.shop_settings = InMemoryShopSettingsRepository(self._settings)
        self._limits: dict[UUID, ShopLimits] = {}
        self.shop_limits = InMemoryShopLimitsRepository(self._limits)
        self._scope: UUID | None = None

    def __call__(self, shop_id: UUID | None = None, *, system: bool = False) -> InMemoryCatalogUow:
        self._scope = shop_id
        stores = self._stores.setdefault(shop_id, ({}, {}, {}))
        self.products = InMemoryProductRepository(stores[0])
        self.categories = InMemoryCategoryRepository(stores[1])
        self.providers = InMemoryProviderRepository(stores[2])
        return self

    def _repositories(self) -> list[TrackingRepository]:
        return [self.products, self.categories, self.providers]
