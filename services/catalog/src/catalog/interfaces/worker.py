"""Event subscriptions of catalog-service."""

from __future__ import annotations

from typing import Any

from gnango_messaging import Handler
from gnango_web.runtime import sync_handler

from catalog.application.ports import ProductCache
from catalog.application.use_cases import OnShopChanged, OnStockChanged, OnSubscriptionChanged


def handlers(uow_factory: Any, product_cache: ProductCache) -> dict[str, Handler]:
    on_shop = sync_handler(OnShopChanged(uow_factory))
    return {
        "account.shop.created.v1": on_shop,
        "account.shop.updated.v1": on_shop,
        "account.subscription.changed.v1": sync_handler(OnSubscriptionChanged(uow_factory)),
        "inventory.stock.changed.v1": sync_handler(OnStockChanged(uow_factory, product_cache)),
    }
