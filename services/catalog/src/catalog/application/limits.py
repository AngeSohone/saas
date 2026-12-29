"""The shop's plan limits, set by account (account.subscription.changed.v1) and enforced here.

- **Products:** active products only. An archived product does not count, so archiving makes room.
- **Storage:** the shop's photos and videos that a product still uses, plus those uploaded in the
  last 24 hours (a product being created has not saved its photos yet). A photo replaced or removed
  from every product stops counting after a day. Nothing is deleted: a campaign or a social
  catalogue may still show it.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from catalog.application.ports import MediaStore, UowFactory
from catalog.domain.model import ShopLimits

RECENT_UPLOAD = timedelta(hours=24)
_KEY = re.compile(r"products/[0-9a-f-]{36}/[0-9a-f-]{36}\.(?:jpg|mp4)$")


def limits_of(uow: Any, shop_id: UUID) -> ShopLimits:
    """No event yet (a shop opened before limits existed): unlimited, until account announces the plan."""
    return uow.shop_limits.get(shop_id) or ShopLimits(shop_id)


def ensure_product_room(uow: Any, shop_id: UUID, adding: int) -> None:
    limits = limits_of(uow, shop_id)
    if limits.max_products is None or adding <= 0:
        return
    limits.check_products(uow.products.count_active(), adding)


def storage_used(store: MediaStore, shop_id: UUID, used_urls: set[str], now: datetime) -> int:
    """Bytes the storage limit counts for the shop (see the module docstring)."""
    used = {m.group(0) for url in used_urls if (m := _KEY.search(url))}
    return sum(
        f.size
        for f in store.files(f"products/{shop_id}/")
        if f.key in used or now - f.modified < RECENT_UPLOAD
    )


def ensure_storage_room(
    uow_factory: UowFactory, store: MediaStore, shop_id: UUID, adding_bytes: int, now: datetime
) -> None:
    with uow_factory(shop_id) as uow:
        limits = limits_of(uow, shop_id)
        if limits.max_storage_mb is None:
            return
        urls = uow.products.media_urls()
    limits.check_storage(storage_used(store, shop_id, urls, now), adding_bytes)
