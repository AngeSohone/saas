"""SocialPublisher adapters: the dev sandbox, and Meta commerce catalogues (Facebook Shop, Instagram,
WhatsApp Business), published with each shop's own access token. TikTok Shop needs its category mapping
and partner app first: no adapter yet."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import httpx
from gnango_kernel.money import Money

from marketing.application.listing import listing_of
from marketing.application.ports import ChannelUnavailable, Post, PublishResult, SecretBox
from marketing.domain.model import Channel, ShopProfile

log = logging.getLogger(__name__)


class SandboxPublisher:
    """Dev: accepts every valid product and returns fake ids; nothing leaves Gnango."""

    sandbox = True

    def __init__(self) -> None:
        self.sent: list[tuple[Channel, str, list[Post]]] = []

    def publish(
        self, channel: Channel, target_id: str, shop: ShopProfile, posts: list[Post]
    ) -> PublishResult:
        self.sent.append((channel, target_id, posts))
        return PublishResult(
            published={
                str(p.item.variant_id): f"sandbox-{channel.value}-{str(p.item.variant_id)[-8:]}"
                for p in posts
            }
        )


def meta_price(m: Money) -> str:
    """Meta catalogue price: major units and ISO currency, e.g. "15000 XOF", "24.90 EUR"."""
    major = Decimal(m.amount_minor).scaleb(-m.currency.exponent)
    return f"{major:.{m.currency.exponent}f} {m.currency.value}"


def meta_item(post: Post) -> dict[str, Any]:
    item, listing = post.item, listing_of(post.item, post.link)
    assert listing.price is not None and listing.images  # publishable() filtered the rest
    data: dict[str, Any] = {
        "id": item.sku or str(item.variant_id),  # retailer id: stable, so a second publication updates
        "title": listing.title,
        "description": listing.description,
        "availability": "in stock",
        "condition": "new",
        "price": meta_price(listing.price),
        "link": listing.link,  # Gnango payment page: quantity, then SPI QR code or card
        "image_link": listing.images[0],
    }
    if listing.images[1:]:
        data["additional_image_link"] = list(listing.images[1:])
    if listing.quantity is not None:  # a reception's quantity; a product's own post leaves stock to Meta
        data["quantity_to_sell_on_facebook"] = listing.quantity
    if listing.brand:
        data["brand"] = listing.brand
    return {"method": "UPDATE", "data": data}


BATCH = 1000  # items per Meta call (the API accepts up to 5000)


class MetaCatalogPublisher:
    """Graph API `/{catalog_id}/items_batch` with the shop's own access token (unsealed here, never logged).
    Facebook Shop, Instagram Shopping and the WhatsApp Business catalogue
    all read a Meta catalogue: the channel only decides which catalogue id is used."""

    sandbox = False
    needs_shop_token = True  # each shop's own access token (from the owner's sign-in), not a platform one

    def __init__(self, secrets: SecretBox, graph_version: str = "v21.0", client: httpx.Client | None = None):
        self._secrets = secrets
        self._base = f"https://graph.facebook.com/{graph_version}"
        self._client = client or httpx.Client(timeout=20)

    def publish(
        self, channel: Channel, target_id: str, shop: ShopProfile, posts: list[Post]
    ) -> PublishResult:
        if channel not in (Channel.FACEBOOK, Channel.WHATSAPP):
            raise ChannelUnavailable(f"Meta does not publish to {channel.value}")
        sealed = shop.meta_token_sealed
        token = self._secrets.open(sealed) if sealed else None
        if not token:
            raise ChannelUnavailable(
                "this shop has no Meta connection yet: the owner connects it on the shop page"
            )
        if not shop.meta_token_usable(datetime.now(UTC)):
            raise ChannelUnavailable("the Meta connection expired: the owner reconnects on the shop page")
        published: dict[str, str] = {}
        failed: dict[str, str] = {}
        for start in range(0, len(posts), BATCH):  # a whole catalogue goes in several calls
            chunk = posts[start : start + BATCH]
            try:
                r = self._client.post(
                    f"{self._base}/{target_id}/items_batch",
                    data={
                        "access_token": token,
                        "item_type": "PRODUCT_ITEM",
                        "allow_upsert": "true",
                        "requests": json.dumps([meta_item(p) for p in chunk]),
                    },
                )
            except httpx.HTTPError as e:
                raise ChannelUnavailable(f"Meta is unreachable: {e.__class__.__name__}") from e
            body = (
                r.json()
                if r.headers.get("content-type", "").startswith(("application/json", "text/javascript"))
                else {}
            )
            if r.status_code >= 400 or "error" in body:
                message = (body.get("error") or {}).get("message", f"HTTP {r.status_code}")
                log.warning("meta items_batch refused", extra={"catalog": target_id, "status": r.status_code})
                failed.update({str(p.item.variant_id): message for p in chunk})
            else:
                # accepted for processing; Meta reports per-item problems later on the batch handle
                published.update({str(p.item.variant_id): meta_item(p)["data"]["id"] for p in chunk})
        return PublishResult(published=published, failed=failed)
