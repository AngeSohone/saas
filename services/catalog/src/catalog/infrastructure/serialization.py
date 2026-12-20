"""Product <-> plain dict, shared by the cache adapter (and handy for fixtures)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from gnango_kernel.money import Currency, Money

from catalog.domain.model import Product, Variant
from catalog.domain.values import Barcode, QrCode, Sku, Unit


def money_to_dict(m: Money | None) -> dict[str, Any] | None:
    return None if m is None else {"amount": m.amount_minor, "currency": m.currency.value}


def money_from_dict(d: dict[str, Any] | None) -> Money | None:
    return None if d is None else Money(int(d["amount"]), Currency(d["currency"]))


def variant_to_dict(v: Variant) -> dict[str, Any]:
    return {
        "id": str(v.id),
        "sku": v.sku.value,
        "barcode": v.barcode.value if v.barcode else None,
        "qr_code": v.qr_code.value if v.qr_code else None,
        "attributes": v.attributes,
        "title": v.title,
        "prices": [money_to_dict(p) for p in v.prices.values()],
        "min_stock": v.min_stock,
        "active": v.active,
        "cost_price": money_to_dict(v.cost_price),
    }


def variant_from_dict(d: dict[str, Any]) -> Variant:
    prices = [money_from_dict(p) for p in d["prices"]]
    return Variant(
        id=UUID(d["id"]),
        sku=Sku(d["sku"]),
        barcode=Barcode(d["barcode"]) if d.get("barcode") else None,
        qr_code=QrCode(d["qr_code"]) if d.get("qr_code") else None,
        attributes=dict(d.get("attributes") or {}),
        title=d.get("title"),
        prices={p.currency: p for p in prices if p},
        min_stock=int(d.get("min_stock", 0)),
        active=bool(d.get("active", True)),
        cost_price=money_from_dict(d.get("cost_price")),
    )


def product_to_dict(p: Product) -> dict[str, Any]:
    return {
        "id": str(p.id),
        "shop_id": str(p.shop_id),
        "name": p.name,
        "category_id": str(p.category_id) if p.category_id else None,
        "brand": p.brand,
        "description": p.description,
        "unit": p.unit.value,
        "tax_rate": str(p.tax_rate) if p.tax_rate is not None else None,
        "discount": p.discount,
        "images": p.images,
        "video": p.video,
        "active": p.active,
        "published": p.published,
        "provider_id": str(p.provider_id) if p.provider_id else None,
        "version": p.version,
        "variants": [variant_to_dict(v) for v in p.variants],
    }


def product_from_dict(d: dict[str, Any]) -> Product:
    return Product(
        id=UUID(d["id"]),
        shop_id=UUID(d["shop_id"]),
        name=d["name"],
        variants=[variant_from_dict(v) for v in d["variants"]],
        category_id=UUID(d["category_id"]) if d.get("category_id") else None,
        brand=d.get("brand"),
        description=d.get("description"),
        unit=Unit(d["unit"]),
        tax_rate=Decimal(d["tax_rate"]) if d.get("tax_rate") is not None else None,
        discount=d.get("discount"),
        images=list(d.get("images") or []),
        video=d.get("video"),
        active=bool(d["active"]),
        published=bool(d.get("published", True)),
        provider_id=UUID(d["provider_id"]) if d.get("provider_id") else None,
        version=int(d["version"]),
    )
