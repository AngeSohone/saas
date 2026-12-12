from __future__ import annotations

from uuid import UUID

from gnango_web.cache import Cache, get_json, set_json

from catalog.domain.model import Product
from catalog.infrastructure.serialization import product_from_dict, product_to_dict


class KeyValueProductCache:
    """ProductCache on top of the shared Cache port (Redis in production)."""

    def __init__(self, cache: Cache, ttl_seconds: int = 300) -> None:
        self._cache = cache
        self._ttl = ttl_seconds

    @staticmethod
    def _key(shop_id: UUID, product_id: UUID) -> str:
        return f"product:{shop_id}:{product_id}"

    def get(self, shop_id: UUID, product_id: UUID) -> Product | None:
        data = get_json(self._cache, self._key(shop_id, product_id))
        return product_from_dict(data) if data else None

    def put(self, product: Product) -> None:
        set_json(self._cache, self._key(product.shop_id, product.id), product_to_dict(product), self._ttl)

    def evict(self, shop_id: UUID, product_id: UUID) -> None:
        self._cache.delete(self._key(shop_id, product_id))
