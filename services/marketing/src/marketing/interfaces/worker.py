"""Event subscriptions of marketing-service."""

from __future__ import annotations

from typing import Any

from gnango_kernel.clock import SystemClock
from gnango_messaging import Handler
from gnango_web.runtime import sync_handler

from marketing.application.use_cases import OnProductChanged, OnShopChanged, OnSupplyReceived


def handlers(uow_factory: Any) -> dict[str, Handler]:
    on_shop = sync_handler(OnShopChanged(uow_factory))
    on_product = sync_handler(OnProductChanged(uow_factory))
    return {
        "account.shop.created.v1": on_shop,
        "account.shop.updated.v1": on_shop,
        "account.subscription.changed.v1": on_shop,
        "catalog.product.created.v1": on_product,
        "catalog.product.updated.v1": on_product,
        "catalog.product.archived.v1": on_product,
        "inventory.supply.received.v1": sync_handler(OnSupplyReceived(uow_factory, SystemClock())),
    }
