"""What sales-service learns from the other services' events."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from gnango_kernel.markets import Market, market_for_country
from gnango_kernel.money import Currency, Money

from sales.application.ports import UowFactory
from sales.domain.model import CategoryRef, ProductRef, VariantInfo

CONSUMER = "sales"
#: account statuses in which the shop is closed to its customers
BLOCKED_STATUSES = frozenset({"expired", "suspended"})


def _money(d: dict[str, Any]) -> Money:
    return Money(int(d["amount"]), Currency(d["currency"]))


class _Consumer:
    uow: UowFactory

    def consume(self, envelope: dict[str, Any], apply: Any) -> None:
        shop_id = UUID(envelope["shopid"])
        with self.uow(shop_id) as uow:
            if uow.inbox_seen(envelope["id"], CONSUMER):
                return
            apply(uow, shop_id, envelope)
            uow.mark_inbox(envelope["id"], CONSUMER, envelope["type"])
            uow.commit()


@dataclass(frozen=True)
class OnShopChanged(_Consumer):
    """account.shop.created/updated.v1 -> name, currency, country and market (payment methods)."""

    uow: UowFactory

    def __call__(self, envelope: dict[str, Any]) -> None:
        self.consume(envelope, self._apply)

    @staticmethod
    def _apply(uow: Any, shop_id: UUID, envelope: dict[str, Any]) -> None:
        data = envelope["data"]
        shop = uow.shops.lock(shop_id)
        shop.name = data.get("name") or shop.name
        shop.slug = data.get("slug") or shop.slug  # additive field of account.shop.*.v1
        if "logo" in data:
            shop.logo = data["logo"] or None
        if "manual_payments" in data:  # additive field: how the owner is paid directly (PayPal, bank)
            shop.manual_payments = dict(data["manual_payments"] or {})
        if data.get("currency"):
            shop.currency = Currency(data["currency"])
        if data.get("country"):
            shop.country = data["country"]
            shop.market = Market(data["market"]) if data.get("market") else market_for_country(shop.country)
        if data.get("tax_rate") is not None:
            shop.tax_rate = Decimal(str(data["tax_rate"]))
        if "delivery_fee" in data:  # additive fields of account.shop.updated.v1
            shop.delivery_fee = int(data["delivery_fee"] or 0)
            shop.free_delivery_from = (
                int(data["free_delivery_from"]) if data.get("free_delivery_from") else None
            )
            shop.express_fee = int(data["express_fee"]) if data.get("express_fee") else None
        uow.shops.save(shop)


@dataclass(frozen=True)
class OnSubscriptionChanged(_Consumer):
    """account.subscription.changed.v1 -> may the shop take online payments (plan, approved payouts,
    blocked)."""

    uow: UowFactory

    def __call__(self, envelope: dict[str, Any]) -> None:
        self.consume(envelope, self._apply)

    @staticmethod
    def _apply(uow: Any, shop_id: UUID, envelope: dict[str, Any]) -> None:
        data = envelope["data"]
        version = int(envelope.get("aggregateversion") or 0)
        shop = uow.shops.lock(shop_id)
        if version and shop.subscription_version > version:
            return  # arrived late: a newer state is already known
        shop.features = frozenset(data.get("features") or ())
        shop.blocked = data.get("status") in BLOCKED_STATUSES
        ends_at = data.get("ends_at")
        shop.plan_ends_at = datetime.fromisoformat(ends_at) if ends_at else None
        shop.stripe_account_id = data.get("stripe_account_id") or None
        shop.spi_merchant_id = data.get("spi_merchant_id") or None
        shop.subscription_version = max(version, shop.subscription_version)
        uow.shops.save(shop)


@dataclass(frozen=True)
class OnCategoryChanged(_Consumer):
    """catalog.category.upserted.v1 -> the category names the shared catalogue groups products by."""

    uow: UowFactory

    def __call__(self, envelope: dict[str, Any]) -> None:
        self.consume(envelope, self._apply)

    @staticmethod
    def _apply(uow: Any, shop_id: UUID, envelope: dict[str, Any]) -> None:
        data, category_id = envelope["data"], UUID(envelope["subject"])
        version = int(envelope.get("aggregateversion") or 0)
        known = uow.categories.get(category_id)
        if known and version and known.version > version:
            return  # arrived late
        parent = data.get("parent_id")
        uow.categories.upsert(
            CategoryRef(category_id, shop_id, data["name"], UUID(parent) if parent else None, version)
        )


@dataclass(frozen=True)
class OnProductChanged(_Consumer):
    """catalog.product.created/updated/archived.v1 -> what the payment page sells, at which price."""

    uow: UowFactory

    def __call__(self, envelope: dict[str, Any]) -> None:
        self.consume(envelope, self._apply)

    @staticmethod
    def _apply(uow: Any, shop_id: UUID, envelope: dict[str, Any]) -> None:
        data, product_id = envelope["data"], UUID(envelope["subject"])
        version = int(envelope.get("aggregateversion") or 0)
        known = uow.products.get(product_id, lock=True)
        if known and version and known.version > version:
            return  # arrived late
        if envelope["type"] == "catalog.product.archived.v1":
            if known:
                known.active, known.version = False, max(version, known.version)
                uow.products.upsert(known)
            return
        uow.products.upsert(
            ProductRef(
                product_id=product_id,
                shop_id=shop_id,
                name=data["name"],
                description=data.get("description"),
                brand=data.get("brand"),
                images=list(data.get("images") or []),
                video=data.get("video"),
                active=bool(data.get("active", True)),
                published=bool(data.get("published", True)),
                variants={
                    UUID(v["variant_id"]): VariantInfo(
                        sku=v.get("sku", ""),
                        attributes=dict(v.get("attributes") or {}),
                        prices=tuple(_money(p) for p in v.get("prices") or []),
                        title=v.get("title") or None,
                    )
                    for v in data.get("variants", [])
                    if v.get("active", True)
                },
                version=version,
                tax_rate=Decimal(str(data["tax_rate"])) if data.get("tax_rate") is not None else None,
                category_id=UUID(data["category_id"]) if data.get("category_id") else None,
                discount=data.get("discount") or None,
            )
        )


@dataclass(frozen=True)
class OnStockChanged(_Consumer):
    """inventory.stock.changed.v1 -> units available (shown on the payment page)."""

    uow: UowFactory

    def __call__(self, envelope: dict[str, Any]) -> None:
        self.consume(envelope, self._apply)

    @staticmethod
    def _apply(uow: Any, shop_id: UUID, envelope: dict[str, Any]) -> None:
        data = envelope["data"]
        uow.availability.set(
            UUID(data["variant_id"]),
            UUID(data["location_id"]),
            int(data["available"]),
            int(envelope.get("aggregateversion") or 0),
        )


@dataclass(frozen=True)
class OnReservation(_Consumer):
    """inventory.reservation.held/refused/expired.v1 -> the order can be paid, is out of stock, or its units
    are free again (a later payment must find them still in stock)."""

    uow: UowFactory

    def __call__(self, envelope: dict[str, Any]) -> None:
        self.consume(envelope, self._apply)

    @staticmethod
    def _apply(uow: Any, shop_id: UUID, envelope: dict[str, Any]) -> None:
        data = envelope["data"]
        try:
            order_id = UUID(data["reference"])
        except ValueError:
            return  # a hold made through the API for something else
        order = uow.orders.get(order_id, for_update=True)
        if order is None:
            return
        if envelope["type"] == "inventory.reservation.held.v1":
            order.stock_held(datetime.fromisoformat(data["expires_at"]))
        elif envelope["type"] == "inventory.reservation.expired.v1":
            order.hold_ended(
                datetime.fromisoformat(envelope["time"]) if envelope.get("time") else datetime.now(UTC)
            )
        else:
            order.stock_refused(list(data.get("shortages") or []))
        uow.orders.save(order)
