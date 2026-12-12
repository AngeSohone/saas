import httpx
from gnango_kernel.ids import new_id
from gnango_kernel.money import Currency, Money
from marketing.application.ports import Post
from marketing.domain.model import CampaignItem, Channel, ShopProfile
from marketing.infrastructure.publishers import MetaCatalogPublisher


def post():
    item = CampaignItem(
        new_id(), new_id(), "Wax", 2, sku="WAX-1", price=Money(15000, Currency.XOF), image="https://i/w.jpg"
    )
    return Post(item, "https://gnango.com/p/1")


def publisher(handler):
    return MetaCatalogPublisher("tok", client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_meta_batch_sends_the_catalogue_items():
    seen = {}

    def handler(request):
        seen["url"], seen["body"] = str(request.url), request.content.decode()
        return httpx.Response(200, json={"handles": ["h1"]})

    p = post()
    result = publisher(handler).publish(Channel.FACEBOOK, "777", ShopProfile(new_id()), [p])
    assert (
        seen["url"].endswith("/777/items_batch")
        and "WAX-1" in seen["body"]
        and "PRODUCT_ITEM" in seen["body"]
    )
    assert result.published == {str(p.item.variant_id): "WAX-1"}


def test_meta_refusal_marks_every_product_failed_with_the_reason():
    p = post()
    result = publisher(lambda r: httpx.Response(400, json={"error": {"message": "Invalid catalog"}})).publish(
        Channel.WHATSAPP, "1", ShopProfile(new_id()), [p]
    )
    assert result.failed == {str(p.item.variant_id): "Invalid catalog"} and not result.published
