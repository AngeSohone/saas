"""Product types: what a shop sells. A platform admin picks them when opening a shop; the catalogue then
gets one category per type, and the product form offers the variant options (size, colour…) that fit it."""

from __future__ import annotations

PRODUCT_TYPES: tuple[str, ...] = ("clothing", "shoes", "food", "beauty", "electronics", "home", "other")

CATEGORY_NAMES: dict[str, dict[str, str]] = {
    "fr": {
        "clothing": "Vêtements",
        "shoes": "Chaussures",
        "food": "Alimentaire",
        "beauty": "Beauté et soins",
        "electronics": "Électronique",
        "home": "Maison et déco",
        "other": "Autres",
    },
    "en": {
        "clothing": "Clothing",
        "shoes": "Shoes",
        "food": "Food",
        "beauty": "Beauty and care",
        "electronics": "Electronics",
        "home": "Home and decor",
        "other": "Other",
    },
}


def clean_product_types(values: list[str] | None) -> list[str]:
    """Known types only, without duplicates, in the platform's order. Raises ValueError on an unknown one."""
    wanted = {v.strip().lower() for v in values or [] if v and v.strip()}
    unknown = wanted - set(PRODUCT_TYPES)
    if unknown:
        raise ValueError(f"unknown product type: {sorted(unknown)[0]}")
    return [t for t in PRODUCT_TYPES if t in wanted]


def category_name(product_type: str, language: str) -> str:
    names = CATEGORY_NAMES.get(language) or CATEGORY_NAMES["fr"]
    return names.get(product_type, product_type)
