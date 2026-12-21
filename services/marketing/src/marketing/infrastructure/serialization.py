from __future__ import annotations

from typing import Any
from uuid import UUID

from gnango_kernel.money import Currency, Money

from marketing.domain.model import CampaignItem, VariantInfo


def money_dict(m: Money | None) -> dict[str, Any] | None:
    return m.as_dict() if m else None


def money_of(d: dict[str, Any] | None) -> Money | None:
    return Money(int(d["amount"]), Currency(d["currency"])) if d else None


def item_dict(i: CampaignItem) -> dict[str, Any]:
    return {
        "variant_id": str(i.variant_id),
        "product_id": str(i.product_id) if i.product_id else None,
        "title": i.title,
        "quantity": i.quantity,
        "sku": i.sku,
        "description": i.description,
        "brand": i.brand,
        "price": money_dict(i.price),
        "image": i.image,
        "images": list(i.images),
        "product_version": i.product_version,
    }


def item_of(d: dict[str, Any]) -> CampaignItem:
    return CampaignItem(
        variant_id=UUID(d["variant_id"]),
        product_id=UUID(d["product_id"]) if d.get("product_id") else None,
        title=d["title"],
        quantity=int(d["quantity"]) if d.get("quantity") is not None else None,
        sku=d.get("sku"),
        description=d.get("description"),
        brand=d.get("brand"),
        price=money_of(d.get("price")),
        image=d.get("image"),
        images=tuple(d.get("images") or ([d["image"]] if d.get("image") else [])),
        product_version=int(d.get("product_version") or 0),
    )


def variants_dict(variants: dict[UUID, VariantInfo]) -> dict[str, Any]:
    return {
        str(k): {
            "sku": v.sku,
            "attributes": v.attributes,
            "prices": [p.as_dict() for p in v.prices],
            "name": v.name,
        }
        for k, v in variants.items()
    }


def variants_of(d: dict[str, Any]) -> dict[UUID, VariantInfo]:
    return {
        UUID(k): VariantInfo(
            v.get("sku", ""),
            dict(v.get("attributes", {})),
            tuple(Money(int(p["amount"]), Currency(p["currency"])) for p in v["prices"]),
            v.get("name"),
        )
        for k, v in d.items()
    }
