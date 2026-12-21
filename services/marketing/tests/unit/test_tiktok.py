import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from gnango_kernel.ids import new_id
from gnango_kernel.money import Currency, Money
from marketing.application.ports import ChannelUnavailable, Post
from marketing.domain.model import CampaignItem, Channel, ShopProfile
from marketing.infrastructure import social_login as sl
from marketing.infrastructure.social_login import TikTokShopLogin
from marketing.infrastructure.tiktok import TikTokPublisher, sign

NOW = datetime(2026, 12, 21, 9, tzinfo=UTC)
SHOP, TIKTOK_SHOP = new_id(), "7495-awa"
SECRET = "app-secret"


class Box:
    def seal(self, plaintext):
        return "sealed:" + plaintext

    def open(self, sealed):
        return sealed.removeprefix("sealed:")


def shop(*, expires=NOW + timedelta(days=5), token=True):
    bundle = json.dumps({"a": "ACCESS", "r": "REFRESH", "ae": 0, "re": 0})
    profile = ShopProfile(SHOP, tiktok_shop_id=TIKTOK_SHOP, features=frozenset({"social.tiktok"}))
    if token:
        profile.set_tiktok_token(Box().seal(bundle), expires)
    return profile


def item(product, title, quantity=None, sku=None):
    return CampaignItem(
        variant_id=new_id(), product_id=product, title=title, quantity=quantity, sku=sku,
        description="Pagne 6 yards", price=Money(2500, Currency.EUR), image="https://img.example/wax.jpg",
        images=("https://img.example/wax.jpg",),
    )  # fmt: skip


class FakeTikTok:
    def __init__(self, refuse_create=False):
        self.calls: list[httpx.Request] = []
        self.refuse_create = refuse_create

    def client(self):
        def handler(request: httpx.Request) -> httpx.Response:
            self.calls.append(request)
            path = request.url.path
            if request.url.host == "img.example":
                return httpx.Response(200, content=b"JPEG", headers={"content-type": "image/jpeg"})
            data: dict = {}
            if path == "/authorization/202309/shops":
                data = {"shops": [{"id": TIKTOK_SHOP, "cipher": "CIPHER"}, {"id": "other", "cipher": "X"}]}
            elif path == "/logistics/202309/warehouses":
                data = {
                    "warehouses": [
                        {"id": "W1", "type": "RETURN_WAREHOUSE"},
                        {"id": "W2", "type": "SALES_WAREHOUSE"},
                    ]
                }
            elif path == "/product/202309/images/upload":
                data = {"uri": "tos-img-1"}
            elif path == "/product/202309/categories/recommend":
                data = {"leaf_category": {"id": "601"}}
            elif path.startswith("/product/202309/products"):
                if self.refuse_create:
                    return httpx.Response(200, json={"code": 12052, "message": "Brand not authorised"})
                data = {"product_id": "TT-1"}
            return httpx.Response(200, json={"code": 0, "message": "Success", "data": data})

        return httpx.Client(transport=httpx.MockTransport(handler))

    def last(self, path_prefix):
        return [c for c in self.calls if c.url.path.startswith(path_prefix)][-1]


def publisher(api):
    return TikTokPublisher("KEY", SECRET, Box(), client=api.client, clock=lambda: NOW.timestamp())


def test_variants_of_a_product_become_the_skus_of_one_tiktok_product_saved_as_a_draft_without_stock():
    api, product = FakeTikTok(), new_id()
    a, b = item(product, "Wax Rouge", sku="WAX-R"), item(product, "Wax Bleu", sku="WAX-B")
    result = publisher(api).publish(
        Channel.TIKTOK, TIKTOK_SHOP, shop(), [Post(a, "https://l/a"), Post(b, "https://l/b")]
    )
    assert result.published == {str(a.variant_id): "TT-1", str(b.variant_id): "TT-1"} and not result.failed
    create = api.last("/product/202309/products")
    assert create.method == "POST" and create.headers["x-tts-access-token"] == "ACCESS"
    assert create.url.params["shop_cipher"] == "CIPHER" and create.url.params["app_key"] == "KEY"
    body = json.loads(create.content)
    assert body["save_mode"] == "AS_DRAFT"  # stock unknown: the owner sets it in the Seller Center
    assert body["category_id"] == "601" and body["main_images"] == [{"uri": "tos-img-1"}]
    assert [s["seller_sku"] for s in body["skus"]] == ["WAX-R", "WAX-B"]
    assert body["skus"][0]["price"] == {"amount": "25.00", "currency": "EUR"}
    assert body["skus"][0]["inventory"] == [{"warehouse_id": "W2", "quantity": 0}]  # the sales warehouse
    assert body["skus"][0]["sales_attributes"][0]["value_name"] == "Wax Rouge"
    assert body["package_weight"] == {"value": "0.500", "unit": "KILOGRAM"}


def test_the_request_signature_covers_the_path_the_sorted_parameters_and_the_body():
    api = FakeTikTok()
    publisher(api).publish(Channel.TIKTOK, TIKTOK_SHOP, shop(), [Post(item(new_id(), "Wax"), "https://l")])
    create = api.last("/product/202309/products")
    params = {k: v for k, v in create.url.params.items() if k != "sign"}
    assert create.url.params["sign"] == sign(SECRET, create.url.path, params, create.content)
    assert sign("s", "/p", {"b": "2", "a": "1", "sign": "x", "access_token": "y"}, b"{}") == sign(
        "s", "/p", {"a": "1", "b": "2"}, b"{}"
    )


def test_a_reception_with_quantities_is_listed_and_a_second_publication_updates_the_product():
    api, product = FakeTikTok(), new_id()
    posted = item(product, "Wax", quantity=7)
    publisher(api).publish(Channel.TIKTOK, TIKTOK_SHOP, shop(), [Post(posted, "https://l")])
    body = json.loads(api.last("/product/202309/products").content)
    assert body["save_mode"] == "LISTING" and body["skus"][0]["inventory"][0]["quantity"] == 7
    publisher(api).publish(Channel.TIKTOK, TIKTOK_SHOP, shop(), [Post(posted, "https://l", known_id="TT-1")])
    update = api.last("/product/202309/products")
    assert update.method == "PUT" and update.url.path.endswith("/products/TT-1")


def test_a_refusal_is_reported_per_variant_not_for_the_whole_post():
    api = FakeTikTok(refuse_create=True)
    posted = item(new_id(), "Wax")
    result = publisher(api).publish(Channel.TIKTOK, TIKTOK_SHOP, shop(), [Post(posted, "https://l")])
    assert result.published == {} and result.failed == {str(posted.variant_id): "Brand not authorised"}


def test_no_connection_an_expired_one_or_an_unlinked_shop_stop_the_publication():
    posts = [Post(item(new_id(), "Wax"), "https://l")]
    with pytest.raises(ChannelUnavailable, match="no TikTok connection"):
        publisher(FakeTikTok()).publish(Channel.TIKTOK, TIKTOK_SHOP, shop(token=False), posts)
    with pytest.raises(ChannelUnavailable, match="expired"):
        publisher(FakeTikTok()).publish(
            Channel.TIKTOK, TIKTOK_SHOP, shop(expires=NOW - timedelta(days=1)), posts
        )
    with pytest.raises(ChannelUnavailable, match="not authorised"):
        publisher(FakeTikTok()).publish(Channel.TIKTOK, "7777-unknown", shop(), posts)


def test_the_login_keeps_the_sellers_tokens_and_refreshes_them_before_they_end(monkeypatch):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(
            200,
            json={"code": 0, "data": {"access_token": "NEW", "refresh_token": "NEWR",
                                      "access_token_expire_in": int(NOW.timestamp()) + 7 * 86400,
                                      "refresh_token_expire_in": int(NOW.timestamp()) + 90 * 86400}},
        )  # fmt: skip

    real = httpx.Client
    monkeypatch.setattr(sl.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler)))
    login = TikTokShopLogin("KEY", SECRET, "svc")
    far = json.dumps({"a": "A", "r": "R", "ae": int(NOW.timestamp()) + 6 * 86400})
    assert login.long_lived_token(grant=far, now=NOW).token == far and seen == []  # just issued
    near = json.dumps({"a": "A", "r": "R", "ae": int(NOW.timestamp()) + 3600})
    fresh = login.long_lived_token(grant=near, now=NOW)
    assert seen == ["/api/v2/token/refresh"] and json.loads(fresh.token)["a"] == "NEW"
    assert fresh.expires_at == NOW.replace(microsecond=0) + timedelta(days=7)
