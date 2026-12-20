"""Event subscriptions of inventory-service."""

from __future__ import annotations

from typing import Any

from gnango_kernel.clock import SystemClock
from gnango_messaging import Handler
from gnango_web.runtime import sync_handler

from inventory.application.order_events import (
    OnOrderCancelled,
    OnOrderHoldExtended,
    OnOrderPaid,
    OnOrderPlaced,
)
from inventory.application.use_cases import OnOpeningStock, OnProductChanged, OnShopChanged


def handlers(uow_factory: Any) -> dict[str, Handler]:
    on_shop = sync_handler(OnShopChanged(uow_factory))
    on_product = sync_handler(OnProductChanged(uow_factory))
    return {
        "account.shop.created.v1": on_shop,
        "account.shop.updated.v1": on_shop,
        "catalog.product.created.v1": on_product,
        "catalog.product.updated.v1": on_product,
        "catalog.product.archived.v1": on_product,
        "catalog.product.opening-stock.v1": sync_handler(OnOpeningStock(uow_factory, SystemClock())),
        "sales.order.placed.v1": sync_handler(OnOrderPlaced(uow_factory, SystemClock())),
        "sales.order.paid.v1": sync_handler(OnOrderPaid(uow_factory, SystemClock())),
        "sales.order.hold-extended.v1": sync_handler(OnOrderHoldExtended(uow_factory, SystemClock())),
        "sales.order.cancelled.v1": sync_handler(OnOrderCancelled(uow_factory)),
    }
