"""Event subscriptions of sales-service."""

from __future__ import annotations

from typing import Any

from gnango_messaging import Handler
from gnango_web.runtime import sync_handler

from sales.application.emails import OnOrderEmail
from sales.application.projections import (
    OnCategoryChanged,
    OnProductChanged,
    OnReservation,
    OnShopChanged,
    OnStockChanged,
    OnSubscriptionChanged,
)
from sales.infrastructure.mailer import NoMailer


def handlers(uow_factory: Any, mailer: Any = None, web_url: str = "") -> dict[str, Handler]:
    on_shop = sync_handler(OnShopChanged(uow_factory))
    on_product = sync_handler(OnProductChanged(uow_factory))
    on_reservation = sync_handler(OnReservation(uow_factory))
    on_email = sync_handler(OnOrderEmail(uow_factory, mailer or NoMailer(), web_url))
    return {
        "sales.order.paid.v1": on_email,
        "sales.order.shipped.v1": on_email,
        "account.shop.created.v1": on_shop,
        "account.shop.updated.v1": on_shop,
        "account.subscription.changed.v1": sync_handler(OnSubscriptionChanged(uow_factory)),
        "catalog.category.upserted.v1": sync_handler(OnCategoryChanged(uow_factory)),
        "catalog.product.created.v1": on_product,
        "catalog.product.updated.v1": on_product,
        "catalog.product.archived.v1": on_product,
        "inventory.stock.changed.v1": sync_handler(OnStockChanged(uow_factory)),
        "inventory.reservation.held.v1": on_reservation,
        "inventory.reservation.refused.v1": on_reservation,
        "inventory.reservation.expired.v1": on_reservation,
    }
