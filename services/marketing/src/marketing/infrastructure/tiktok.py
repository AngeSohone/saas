"""TikTok Shop publisher (Partner API 202309): products and the whole catalogue, with the shop's own seller
token (from the owner's sign-in), on the shop the owner linked.

Per product group (all the variants of a Gnango product become the SKUs of one TikTok product):
photos are downloaded and uploaded to TikTok, the category is recommended by TikTok from the title and photos,
the product is created (or updated when it was published before), in the shop's first sales warehouse.
A product whose stock is unknown (a product or catalogue post: marketing does not follow stock) is saved as a
DRAFT in the Seller Center for the owner to set the stock and list; a reception's post lists with its
quantity.
Platform defaults (TIKTOK_DEFAULT_*) give the parcel's weight and size, which TikTok requires.
"""

from __future__ import annotations

import hashlib
import hmac
import html
import json
import logging
import time
from collections.abc import Callable
from typing import Any

import httpx

from marketing.application.listing import listing_of
from marketing.application.ports import ChannelUnavailable, Post, PublishResult, SecretBox
from marketing.domain.model import Channel, ShopProfile

log = logging.getLogger(__name__)
TIMEOUT = httpx.Timeout(30.0)
IMAGES_PER_PRODUCT = 4


def sign(secret: str, path: str, params: dict[str, str], body: bytes = b"") -> str:
    """HMAC-SHA256 over secret + path + sorted query parameters (without `sign`, `access_token`) + JSON body +
    secret. A multipart body is not signed."""
    base = "".join(f"{k}{v}" for k, v in sorted(params.items()) if k not in ("sign", "access_token"))
    message = f"{secret}{path}{base}".encode() + body + secret.encode()
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


class TikTokPublisher:
    sandbox = False
    needs_shop_token = True

    def __init__(
        self,
        app_key: str,
        app_secret: str,
        secrets: SecretBox,
        *,
        api_url: str = "https://open-api.tiktokglobalshop.com",
        weight_grams: int = 500,
        size_cm: tuple[int, int, int] = (20, 15, 10),
        client: Callable[[], httpx.Client] | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._key, self._secret, self._secrets = app_key, app_secret, secrets
        self._api, self._weight, self._size = api_url.rstrip("/"), weight_grams, size_cm
        self._client = client or (lambda: httpx.Client(timeout=TIMEOUT, follow_redirects=True))
        self._clock = clock

    # -- one signed call -----------------------------------------------------------------------------------
    def _call(
        self,
        http: httpx.Client,
        method: str,
        path: str,
        token: str,
        *,
        cipher: str | None = None,
        body: dict[str, Any] | None = None,
        file: tuple[str, bytes, str] | None = None,
    ) -> dict[str, Any]:
        params = {"app_key": self._key, "timestamp": str(int(self._clock()))}
        if cipher:
            params["shop_cipher"] = cipher
        raw = json.dumps(body, separators=(",", ":")).encode() if body is not None else b""
        params["sign"] = sign(self._secret, path, params, raw)
        headers = {"x-tts-access-token": token}
        try:
            if file is not None:
                response = http.request(
                    method, f"{self._api}{path}", params=params, headers=headers,
                    files={"data": file}, data={"use_case": "MAIN_IMAGE"},
                )  # fmt: skip
            else:
                headers["content-type"] = "application/json"
                response = http.request(
                    method, f"{self._api}{path}", params=params, headers=headers, content=raw or None
                )
        except httpx.HTTPError as e:
            raise ChannelUnavailable(f"TikTok is unreachable: {e.__class__.__name__}") from e
        try:
            answer = response.json()
        except ValueError:
            answer = {}
        if response.status_code >= 400 or not isinstance(answer, dict) or answer.get("code") not in (0, None):
            message = str((answer or {}).get("message") or f"HTTP {response.status_code}")[:200]
            raise _Refused(message)
        data = answer.get("data")
        return data if isinstance(data, dict) else {}

    # -- publishing ----------------------------------------------------------------------------------------
    def publish(
        self, channel: Channel, target_id: str, shop: ShopProfile, posts: list[Post]
    ) -> PublishResult:
        if channel is not Channel.TIKTOK:
            raise ChannelUnavailable(f"TikTok does not publish to {channel.value}")
        token = self._token(shop)
        published: dict[str, str] = {}
        failed: dict[str, str] = {}
        groups: dict[Any, list[Post]] = {}
        for post in posts:
            groups.setdefault(post.item.product_id or post.item.variant_id, []).append(post)
        try:
            with self._client() as http:
                try:
                    cipher = self._cipher(http, token, target_id)
                    warehouse = self._warehouse(http, token, cipher)
                except _Refused as e:
                    raise ChannelUnavailable(f"TikTok refused the connection: {e}") from e
                for group in groups.values():
                    try:
                        product_id = self._product(http, token, cipher, warehouse, group)
                        published.update({str(p.item.variant_id): product_id for p in group})
                    except _Refused as e:
                        log.warning("tiktok refused a product", extra={"shop": target_id, "reason": str(e)})
                        failed.update({str(p.item.variant_id): str(e) for p in group})
        except ChannelUnavailable:
            raise
        return PublishResult(published=published, failed=failed)

    def _token(self, shop: ShopProfile) -> str:
        sealed = shop.tiktok_token_sealed
        bundle = self._secrets.open(sealed) if sealed else None
        if not bundle:
            raise ChannelUnavailable("this shop has no TikTok connection yet: the owner connects it")
        if not shop.tiktok_token_usable(_now(self._clock)):
            raise ChannelUnavailable("the TikTok connection expired: the owner reconnects on the shop page")
        try:
            return str(json.loads(bundle)["a"])
        except (ValueError, KeyError, TypeError) as e:
            raise ChannelUnavailable("the TikTok connection is unreadable: the owner reconnects") from e

    def _cipher(self, http: httpx.Client, token: str, shop_id: str) -> str:
        data = self._call(http, "GET", "/authorization/202309/shops", token)
        for s in data.get("shops", []):
            if str(s.get("id")) == shop_id and s.get("cipher"):
                return str(s["cipher"])
        raise _Refused("the linked TikTok shop is not authorised for Gnango any more")

    def _warehouse(self, http: httpx.Client, token: str, cipher: str) -> str:
        data = self._call(http, "GET", "/logistics/202309/warehouses", token, cipher=cipher)
        found = [w for w in data.get("warehouses", []) if w.get("id")]
        sales = [w for w in found if w.get("type") == "SALES_WAREHOUSE"] or found
        if not sales:
            raise _Refused("the TikTok shop has no warehouse: create one in the Seller Center")
        return str(sales[0]["id"])

    def _upload(self, http: httpx.Client, token: str, url: str) -> str:
        try:
            image = http.get(url)
            image.raise_for_status()
        except httpx.HTTPError as e:
            raise _Refused(f"photo not readable: {url[:80]}") from e
        name = url.rsplit("/", 1)[-1].split("?")[0] or "photo.jpg"
        mime = image.headers.get("content-type", "image/jpeg").split(";")[0]
        data = self._call(
            http, "POST", "/product/202309/images/upload", token, file=(name, image.content, mime)
        )
        if not data.get("uri"):
            raise _Refused("TikTok gave no photo reference")
        return str(data["uri"])

    def _product(self, http: httpx.Client, token: str, cipher: str, warehouse: str, group: list[Post]) -> str:
        first = listing_of(group[0].item, group[0].link)
        if not first.images or first.price is None:
            raise _Refused("a TikTok product needs a photo and a price")
        uris = [self._upload(http, token, u) for u in first.images[:IMAGES_PER_PRODUCT]]
        category = self._call(
            http, "POST", "/product/202309/categories/recommend", token, cipher=cipher,
            body={"product_title": first.title, "description": first.description,
                  "images": [{"uri": u} for u in uris]},
        )  # fmt: skip
        leaf = (category.get("leaf_category") or {}).get("id") or category.get("category_id")
        if not leaf:
            raise _Refused("TikTok found no category for this product: refine its title or description")
        everything_counted = all(p.item.quantity is not None for p in group)
        skus = []
        for p in group:
            listing = listing_of(p.item, p.link)
            sku: dict[str, Any] = {
                "seller_sku": (p.item.sku or str(p.item.variant_id))[:50],
                "price": {
                    "amount": f"{(listing.price or first.price).to_decimal():.2f}",
                    "currency": (listing.price or first.price).currency.value,
                },
                "inventory": [{"warehouse_id": warehouse, "quantity": p.item.quantity or 0}],
            }
            if len(group) > 1:
                sku["sales_attributes"] = [{"name": "Variante", "value_name": listing.title[:50]}]
            skus.append(sku)
        length, width, height = self._size
        body: dict[str, Any] = {
            "title": first.title[:255],
            "description": f"<p>{html.escape(first.description)}</p>",
            "category_id": str(leaf),
            "main_images": [{"uri": u} for u in uris],
            "save_mode": "LISTING" if everything_counted else "AS_DRAFT",
            "package_weight": {"value": f"{self._weight / 1000:.3f}", "unit": "KILOGRAM"},
            "package_dimensions": {
                "length": str(length),
                "width": str(width),
                "height": str(height),
                "unit": "CENTIMETER",
            },
            "skus": skus,
        }
        known = group[0].known_id
        if known:
            data = self._call(
                http, "PUT", f"/product/202309/products/{known}", token, cipher=cipher, body=body
            )
        else:
            data = self._call(http, "POST", "/product/202309/products", token, cipher=cipher, body=body)
        return str(data.get("product_id") or known or "")


class _Refused(Exception):
    """TikTok answered with an error for this call: the message is shown to the owner."""


def _now(clock: Callable[[], float]) -> Any:
    from datetime import UTC, datetime

    return datetime.fromtimestamp(clock(), UTC)
