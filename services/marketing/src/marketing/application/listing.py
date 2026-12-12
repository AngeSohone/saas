"""A product listing as the social shops receive it: one source for publishing and for the owner's preview."""

from __future__ import annotations

from dataclasses import dataclass

from gnango_kernel.money import Money

from marketing.domain.model import Campaign, CampaignItem

TITLE_MAX = 150  # Meta catalogue limits (TikTok Shop's are wider)
DESCRIPTION_MAX = 5000
BRAND_MAX = 100
IMAGES_MAX = 4  # main + 3 additional


@dataclass(frozen=True)
class Listing:
    title: str
    description: str
    brand: str | None
    price: Money | None
    images: tuple[str, ...]  # main first
    link: str  # the Gnango payment page
    quantity: int | None


def listing_of(item: CampaignItem, link: str) -> Listing:
    images = item.images or ((item.image,) if item.image else ())
    return Listing(
        title=item.title[:TITLE_MAX],
        description=(item.description or item.title)[:DESCRIPTION_MAX],
        brand=item.brand[:BRAND_MAX] if item.brand else None,
        price=item.price,
        images=tuple(images[:IMAGES_MAX]),
        link=link,
        quantity=item.quantity,
    )


def payment_link(storefront_url: str, campaign: Campaign, item: CampaignItem) -> str:
    """The Gnango payment page of a posted variant; `c` attributes the sale to the campaign."""
    base = storefront_url.rstrip("/")
    return f"{base}/p/{campaign.shop_id}/{item.product_id}?v={item.variant_id}&c={campaign.id}"
