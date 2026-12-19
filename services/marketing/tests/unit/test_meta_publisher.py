import httpx
from gnango_kernel.ids import new_id
from gnango_kernel.money import Currency, Money
from marketing.application.ports import ChannelUnavailable, Post
from marketing.domain.model import CampaignItem, Channel, ShopProfile
from marketing.infrastructure.publishers import MetaCatalogPublisher
from marketing.infrastructure.secrets import DEV_KEY, FernetSecretBox

BOX = FernetSecretBox([DEV_KEY])
TOKEN = "EAAB-shop-token-1234567890"


def shop():
    s = ShopProfile(new_id())
    s.set_meta_token(BOX.seal(TOKEN), "…7890")
    return s


def post():
    item = CampaignItem(
        new_id(), new_id(), "Wax", 2, sku="WAX-1", price=Money(15000, Currency.XOF), image="https://i/w.jpg"
    )
    return Post(item, "https://gnango.com/p/1")


def publisher(handler):
    return MetaCatalogPublisher(BOX, client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_meta_batch_sends_the_catalogue_items():
    seen = {}

    def handler(request):
        seen["url"], seen["body"] = str(request.url), request.content.decode()
        seen["token_sent"] = TOKEN in seen["body"]
        return httpx.Response(200, json={"handles": ["h1"]})

    p = post()
    result = publisher(handler).publish(Channel.FACEBOOK, "777", shop(), [p])
    assert (
        seen["url"].endswith("/777/items_batch")
        and "WAX-1" in seen["body"]
        and "PRODUCT_ITEM" in seen["body"]
    )
    assert result.published == {str(p.item.variant_id): "WAX-1"}


def test_meta_refusal_marks_every_product_failed_with_the_reason():
    p = post()
    result = publisher(lambda r: httpx.Response(400, json={"error": {"message": "Invalid catalog"}})).publish(
        Channel.WHATSAPP, "1", shop(), [p]
    )
    assert result.failed == {str(p.item.variant_id): "Invalid catalog"} and not result.published


def test_the_shops_own_token_is_what_is_sent_to_meta():
    seen = {}

    def handler(request):
        seen["body"] = request.content.decode()
        return httpx.Response(200, json={})

    publisher(handler).publish(Channel.FACEBOOK, "777", shop(), [post()])
    assert TOKEN in seen["body"]


def test_a_shop_without_a_usable_token_cannot_publish():
    import pytest

    def never(request):
        raise AssertionError("Meta must not be called")

    with pytest.raises(ChannelUnavailable):
        publisher(never).publish(Channel.FACEBOOK, "777", ShopProfile(new_id()), [post()])
    other_key = ShopProfile(new_id())
    other_key.set_meta_token(
        FernetSecretBox([__import__("cryptography.fernet").fernet.Fernet.generate_key().decode()]).seal(
            "x" * 30
        ),
        "…xxxx",
    )
    with pytest.raises(ChannelUnavailable):
        publisher(never).publish(Channel.FACEBOOK, "777", other_key, [post()])
