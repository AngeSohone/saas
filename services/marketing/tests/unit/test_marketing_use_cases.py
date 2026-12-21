from datetime import UTC, datetime

import pytest
from gnango_kernel.clock import FixedClock
from gnango_kernel.errors import PermissionDenied, VersionConflict
from gnango_kernel.ids import new_id
from gnango_kernel.money import Currency, Money
from gnango_kernel.permissions import Actor, Role
from marketing.application import use_cases as uc
from marketing.application.ports import Post
from marketing.domain.model import (
    Channel,
    ChannelNotIncluded,
    ChannelNotLinked,
    NothingToPublish,
)
from marketing.infrastructure.memory import InMemoryMarketingUow
from marketing.infrastructure.publishers import SandboxPublisher, meta_item, meta_price

SHOP = new_id()
OWNER = Actor.for_role(new_id(), SHOP, Role.OWNER)
VENDOR = Actor.for_role(new_id(), SHOP, Role.VENDOR)
CLOCK = FixedClock(datetime(2026, 12, 5, 9, tzinfo=UTC))
STOREFRONT = "https://gnango.com"


@pytest.fixture
def uow():
    return InMemoryMarketingUow()


def event(type_, data, subject=None, id_=None):
    return {
        "id": id_ or str(new_id()),
        "type": type_,
        "shopid": str(SHOP),
        "subject": str(subject or SHOP),
        "data": data,
    }


def shop(uow, features=("social.share", "social.facebook", "social.whatsapp")):
    uc.OnShopChanged(uow)(event("account.shop.created.v1", {"name": "Boutique Awa", "currency": "XOF"}))
    uc.OnShopChanged(uow)(event("account.subscription.changed.v1", {"features": list(features)}))


def product(uow, variant, *, image=True, price=25000, name="Wax"):
    pid = new_id()
    uc.OnProductChanged(uow)(
        event(
            "catalog.product.created.v1",
            {
                "name": name,
                "description": "Pagne 6 yards",
                "brand": "Vlisco",
                "images": ["https://img.example/wax.jpg"] if image else [],
                "variants": [
                    {
                        "variant_id": str(variant),
                        "sku": f"SKU-{str(variant)[-4:]}",
                        "attributes": {"taille": "6y"},
                        "prices": [{"amount": price, "currency": "XOF"}] if price else [],
                    }
                ],
            },
            subject=pid,
        )
    )
    return pid


def received(uow, supply, lines, id_=None):
    uc.OnSupplyReceived(uow, CLOCK)(
        event(
            "inventory.supply.received.v1",
            {"lines": [{"variant_id": str(v), "label": "L", "quantity": q} for v, q in lines]},
            subject=supply,
            id_=id_,
        )
    )


def test_a_reception_drafts_one_campaign_with_product_details(uow):
    shop(uow)
    a, b = new_id(), new_id()
    product(uow, a)
    product(uow, b, image=False)
    supply = new_id()
    received(uow, supply, [(a, 4), (b, 2)], id_="r1")
    received(uow, supply, [(a, 4), (b, 2)], id_="r1")  # redelivered: once
    received(uow, supply, [(a, 1)])  # second partial reception: added up

    [c] = uc.ListCampaigns(uow)(OWNER, supply_id=supply)
    item_a = next(i for i in c.items if i.variant_id == a)
    assert (item_a.title, item_a.quantity, item_a.price, item_a.sku) == (
        "Wax 6y",
        5,
        Money(25000, Currency.XOF),
        f"SKU-{str(a)[-4:]}",
    )
    assert [i.problems() for i in c.items] == [[], ["no_image"]]
    assert "marketing.campaign.drafted.v1" in uow.event_types()


def test_owner_publishes_publishable_products_with_their_payment_link(uow):
    shop(uow)
    a, b = new_id(), new_id()
    pid = product(uow, a)
    product(uow, b, price=0)
    supply = new_id()
    received(uow, supply, [(a, 3), (b, 1)])
    uc.LinkShopChannels(uow)(
        uc.Operator(new_id(), True),
        SHOP,
        facebook_catalog_id="123",
        whatsapp_catalog_id="456",
        tiktok_shop_id=None,
    )
    sandbox = SandboxPublisher()
    publish = uc.PublishCampaign(uow, CLOCK, dict.fromkeys(Channel, sandbox), STOREFRONT)
    [c] = uc.ListCampaigns(uow)(OWNER, supply_id=supply)

    with pytest.raises(PermissionDenied):
        publish(VENDOR, c.id, channels=[Channel.FACEBOOK], expected_version=c.version)
    with pytest.raises(ChannelNotIncluded):  # TikTok is not in this plan
        publish(OWNER, c.id, channels=[Channel.TIKTOK], expected_version=c.version)

    done = publish(OWNER, c.id, channels=[Channel.FACEBOOK, Channel.WHATSAPP], expected_version=c.version)
    assert [(p.channel, len(p.published)) for p in done.publications] == [
        (Channel.FACEBOOK, 1),
        (Channel.WHATSAPP, 1),
    ]
    channel, target, posts = sandbox.sent[0]
    assert (channel, target, [p.item.variant_id for p in posts]) == (Channel.FACEBOOK, "123", [a])
    assert posts[0].link == f"{STOREFRONT}/p/{SHOP}/{pid}?v={a}&c={c.id}"
    assert done.status.value == "published"
    with pytest.raises(VersionConflict):
        publish(OWNER, c.id, channels=[Channel.FACEBOOK], expected_version=c.version)


def test_publishing_needs_a_linked_account_and_a_publishable_product(uow):
    shop(uow)
    a = new_id()
    product(uow, a, image=False)
    supply = new_id()
    received(uow, supply, [(a, 2)])
    [c] = uc.ListCampaigns(uow)(OWNER, supply_id=supply)
    publish = uc.PublishCampaign(uow, CLOCK, dict.fromkeys(Channel, SandboxPublisher()), STOREFRONT)
    with pytest.raises(NothingToPublish):
        publish(OWNER, c.id, channels=[Channel.FACEBOOK], expected_version=c.version)

    b = new_id()
    product(uow, b)
    received(uow, supply, [(b, 1)])
    [c] = uc.ListCampaigns(uow)(OWNER, supply_id=supply)
    with pytest.raises(ChannelNotLinked):
        publish(OWNER, c.id, channels=[Channel.FACEBOOK], expected_version=c.version)


def test_prepare_builds_the_campaign_of_an_older_supply_once(uow):
    shop(uow)
    a = new_id()
    product(uow, a)
    supply = new_id()
    first = uc.PrepareCampaign(uow, CLOCK)(OWNER, supply, [(a, "Wax", 6)])
    again = uc.PrepareCampaign(uow, CLOCK)(OWNER, supply, [(a, "Wax", 99)])
    assert first.id == again.id and again.items[0].quantity == 6


def test_channel_states_and_admin_only_links(uow):
    shop(uow, features=("social.facebook",))
    with pytest.raises(PermissionDenied):
        uc.LinkShopChannels(uow)(
            uc.Operator(new_id(), False),
            SHOP,
            facebook_catalog_id="1",
            whatsapp_catalog_id=None,
            tiktok_shop_id=None,
        )
    uc.LinkShopChannels(uow)(
        uc.Operator(new_id(), True),
        SHOP,
        facebook_catalog_id=" 99 ",
        whatsapp_catalog_id="",
        tiktok_shop_id=None,
    )
    states = {
        s.channel: s
        for s in uc.GetChannels(
            uow, {Channel.FACEBOOK: SandboxPublisher(), Channel.WHATSAPP: None, Channel.TIKTOK: None}
        )(OWNER)
    }
    assert (
        states[Channel.FACEBOOK].included,
        states[Channel.FACEBOOK].linked,
        states[Channel.FACEBOOK].available,
    ) == (True, True, True)
    assert (states[Channel.WHATSAPP].included, states[Channel.WHATSAPP].linked) == (False, False)
    assert uc.GetShopChannels(uow)(uc.Operator(new_id(), True), SHOP).facebook_catalog_id == "99"


def test_meta_items_carry_major_unit_prices_and_the_payment_link():
    from marketing.application.ports import Post
    from marketing.domain.model import CampaignItem

    assert meta_price(Money(15000, Currency.XOF)) == "15000 XOF"
    assert meta_price(Money(2490, Currency.EUR)) == "24.90 EUR"
    item = CampaignItem(
        new_id(),
        new_id(),
        "Wax 6y",
        3,
        sku="WAX-6",
        price=Money(15000, Currency.XOF),
        image="https://i/x.jpg",
    )
    data = meta_item(Post(item, "https://gnango.com/p/s/p?v=1"))["data"]
    assert (data["id"], data["price"], data["link"], data["quantity_to_sell_on_facebook"]) == (
        "WAX-6",
        "15000 XOF",
        "https://gnango.com/p/s/p?v=1",
        3,
    )


def test_a_photo_added_after_the_reception_reaches_the_campaign(uow):
    shop(uow)
    variant = new_id()
    pid = product(uow, variant, image=False)
    supply = new_id()
    received(uow, supply, [(variant, 3)])
    [before] = uc.ListCampaigns(uow)(OWNER, supply_id=supply)
    assert before.items[0].problems() == ["no_image"]
    uc.OnProductChanged(uow)(
        event(
            "catalog.product.updated.v1",
            {
                "name": "Wax",
                "images": ["https://img.example/new.jpg"],
                "variants": [
                    {"variant_id": str(variant), "sku": "S", "prices": [{"amount": 30000, "currency": "XOF"}]}
                ],
            },
            subject=pid,
        )
    )
    [after] = uc.ListCampaigns(uow)(OWNER, supply_id=supply)
    item = after.items[0]
    assert (item.image, item.price, item.quantity, item.problems()) == (
        "https://img.example/new.jpg",
        Money(30000, Currency.XOF),
        3,  # the received quantity is the campaign's own
        [],
    )


def test_a_product_gets_its_own_post_from_its_page(uow):
    shop(uow)
    variant = new_id()
    pid = product(uow, variant)
    first = uc.PrepareProductCampaign(uow, CLOCK)(OWNER, pid)
    assert uc.PrepareProductCampaign(uow, CLOCK)(OWNER, pid).id == first.id  # one per product
    [item] = first.items
    assert (item.variant_id, item.quantity, item.problems()) == (variant, None, [])
    assert [c.id for c in uc.ListCampaigns(uow)(OWNER, product_id=pid)] == [first.id]
    with pytest.raises(PermissionDenied):
        uc.PrepareProductCampaign(uow, CLOCK)(VENDOR, pid)
    publishers = {Channel.FACEBOOK: SandboxPublisher(), Channel.WHATSAPP: SandboxPublisher()}
    uc.LinkShopChannels(uow)(
        uc.Operator(new_id(), True),
        SHOP,
        facebook_catalog_id="111",
        whatsapp_catalog_id=None,
        tiktok_shop_id=None,
    )
    done = uc.PublishCampaign(uow, CLOCK, publishers, STOREFRONT)(
        OWNER, first.id, channels=[Channel.FACEBOOK], expected_version=first.version
    )
    assert done.publications[-1].published.keys() == {str(variant)}
    assert meta_item(Post(done.items[0], "https://x"))["data"].get("quantity_to_sell_on_facebook") is None


def test_the_whole_catalogue_is_one_post_that_follows_the_products(uow):
    shop(uow)
    with pytest.raises(NothingToPublish):
        uc.PrepareCatalogCampaign(uow, CLOCK)(OWNER)  # nothing to publish yet
    first_variant, second_variant = new_id(), new_id()
    product(uow, first_variant)
    first = uc.PrepareCatalogCampaign(uow, CLOCK)(OWNER)
    assert first.catalog and first.supply_id is None and first.product_id is None
    assert uc.PrepareCatalogCampaign(uow, CLOCK)(OWNER).id == first.id  # one per shop
    with pytest.raises(PermissionDenied):
        uc.PrepareCatalogCampaign(uow, CLOCK)(VENDOR)
    product(uow, second_variant)  # a product added afterwards joins the same post
    again = uc.PrepareCatalogCampaign(uow, CLOCK)(OWNER)
    assert {i.variant_id for i in again.items} == {first_variant, second_variant}
    uc.LinkShopChannels(uow)(
        uc.Operator(new_id(), True),
        SHOP,
        facebook_catalog_id="111",
        whatsapp_catalog_id=None,
        tiktok_shop_id=None,
    )
    done = uc.PublishCampaign(uow, CLOCK, {Channel.FACEBOOK: SandboxPublisher()}, STOREFRONT)(
        OWNER, again.id, channels=[Channel.FACEBOOK], expected_version=again.version
    )
    assert done.publications[-1].published.keys() == {str(first_variant), str(second_variant)}


def test_a_product_without_photo_cannot_be_published_from_its_page(uow):
    shop(uow)
    pid = product(uow, new_id(), image=False)
    campaign = uc.PrepareProductCampaign(uow, CLOCK)(OWNER, pid)
    uc.LinkShopChannels(uow)(
        uc.Operator(new_id(), True),
        SHOP,
        facebook_catalog_id="1",
        whatsapp_catalog_id=None,
        tiktok_shop_id=None,
    )
    with pytest.raises(NothingToPublish):
        uc.PublishCampaign(uow, CLOCK, {Channel.FACEBOOK: SandboxPublisher()}, STOREFRONT)(
            OWNER, campaign.id, channels=[Channel.FACEBOOK], expected_version=campaign.version
        )


def test_all_photos_reach_meta_and_the_preview_shows_what_is_sent():
    from marketing.application.listing import listing_of
    from marketing.domain.model import CampaignItem

    item = CampaignItem(
        variant_id=new_id(),
        product_id=new_id(),
        title="W" * 200,
        quantity=None,
        price=Money(25000, Currency.XOF),
        image="https://img/1.jpg",
        images=("https://img/1.jpg", "https://img/2.jpg", "https://img/3.jpg"),
    )
    sent = meta_item(Post(item, "https://pay"))["data"]
    listing = listing_of(item, "https://pay")
    assert sent["title"] == listing.title == "W" * 150
    assert sent["image_link"] == listing.images[0] == "https://img/1.jpg"
    assert (
        sent["additional_image_link"]
        == list(listing.images[1:])
        == ["https://img/2.jpg", "https://img/3.jpg"]
    )
    assert sent["description"] == listing.description


def test_a_late_product_event_never_overwrites_a_newer_one(uow):
    shop(uow)
    variant, pid = new_id(), new_id()

    def changed(version, images):
        envelope = event(
            "catalog.product.updated.v1",
            {
                "name": "Wax",
                "images": images,
                "variants": [
                    {"variant_id": str(variant), "sku": "S", "prices": [{"amount": 1, "currency": "XOF"}]}
                ],
            },
            subject=pid,
        )
        uc.OnProductChanged(uow)(envelope | {"aggregateversion": version})

    changed(3, ["https://img/b.jpg", "https://img/a.jpg"])  # main photo moved first
    changed(2, ["https://img/a.jpg"])  # delivered late
    campaign = uc.PrepareProductCampaign(uow, CLOCK)(OWNER, pid)
    assert (campaign.items[0].image, campaign.items[0].product_version) == ("https://img/b.jpg", 3)
