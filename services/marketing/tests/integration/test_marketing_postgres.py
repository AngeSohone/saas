"""Against a real PostgreSQL (Podman): migrations, JSON aggregates, variant lookup, RLS, outbox."""

from datetime import UTC, datetime

import pytest
from gnango_db.base import make_engine
from gnango_db.migrations import upgrade_head
from gnango_kernel.clock import FixedClock
from gnango_kernel.ids import new_id
from gnango_kernel.permissions import Actor, Role
from gnango_messaging.tables import OutboxMessage
from gnango_testing.containers import service_database
from marketing.application import use_cases as uc
from marketing.domain.model import Channel
from marketing.infrastructure.publishers import SandboxPublisher
from marketing.infrastructure.sql import sql_uow_factory
from marketing.interfaces.cli import MIGRATIONS
from sqlmodel import Session, select

pytestmark = pytest.mark.integration
CLOCK = FixedClock(datetime(2026, 12, 5, tzinfo=UTC))


@pytest.fixture(scope="module")
def engine(pg_server_url):
    url = service_database(pg_server_url, "marketing")
    upgrade_head(MIGRATIONS, url)
    engine = make_engine(url)
    yield engine
    engine.dispose()


def test_campaign_roundtrip_publication_and_isolation(engine):
    uow = sql_uow_factory(engine)
    shop, variant, product, supply = new_id(), new_id(), new_id(), new_id()
    owner = Actor.for_role(new_id(), shop, Role.OWNER)

    def ev(type_, data, subject):
        return {
            "id": str(new_id()),
            "type": type_,
            "shopid": str(shop),
            "subject": str(subject),
            "data": data,
        }

    uc.OnShopChanged(uow)(ev("account.shop.created.v1", {"name": "Awa", "currency": "XOF"}, shop))
    uc.OnShopChanged(uow)(ev("account.subscription.changed.v1", {"features": ["social.whatsapp"]}, shop))
    for name in ("Wax", "Wax Hollandais"):  # an update replaces the variant refs
        uc.OnProductChanged(uow)(
            ev(
                "catalog.product.updated.v1",
                {
                    "name": name,
                    "images": ["https://img/w.jpg"],
                    "variants": [
                        {
                            "variant_id": str(variant),
                            "sku": "W1",
                            "prices": [{"amount": 9000, "currency": "XOF"}],
                        }
                    ],
                },
                product,
            )
        )
    uc.OnSupplyReceived(uow, CLOCK)(
        ev("inventory.supply.received.v1", {"lines": [{"variant_id": str(variant), "quantity": 2}]}, supply)
    )
    uc.LinkShopChannels(uow)(
        uc.Operator(new_id(), True),
        shop,
        facebook_catalog_id=None,
        whatsapp_catalog_id="42",
        tiktok_shop_id=None,
    )

    [c] = uc.ListCampaigns(uow)(owner, supply_id=supply)
    assert (c.items[0].title, c.items[0].price.amount_minor) == ("Wax Hollandais", 9000)
    done = uc.PublishCampaign(uow, CLOCK, dict.fromkeys(Channel, SandboxPublisher()), "https://g")(
        owner, c.id, channels=[Channel.WHATSAPP], expected_version=c.version
    )
    again = uc.GetCampaign(uow)(owner, c.id)
    assert (
        again.version == done.version == 2
        and again.publications[0].published == done.publications[0].published
    )

    other = Actor.for_role(new_id(), new_id(), Role.OWNER)
    assert uc.ListCampaigns(uow)(other) == []
    with Session(engine) as s:
        keys = {
            m.routing_key for m in s.exec(select(OutboxMessage)).all() if m.envelope["shopid"] == str(shop)
        }
    assert {"marketing.campaign.drafted.v1", "marketing.campaign.published.v1"} <= keys


def test_social_posts_roundtrip_due_and_isolation(engine):
    from datetime import timedelta

    from marketing.domain.social_posts import NetworkResult, PostStatus, SocialPost

    uow = sql_uow_factory(engine)
    a, b = new_id(), new_id()
    now = CLOCK.now()
    with uow(a) as u:
        shop = u.shops.lock(a)
        shop.connect_page(page_id="P1", page_name="Awa", sealed_token="sealed", instagram_id="I1")
        u.shops.upsert(shop)
        post = SocialPost.compose(
            shop_id=a, text="Wax", images=["https://img/a.jpg"], networks=["facebook", "instagram"],
            now=now, by=None, scheduled_at=now + timedelta(hours=1),
        )  # fmt: skip
        u.social_posts.add(post)
        u.commit()
    with uow(system=True) as u:
        assert u.social_posts.due(now, 10) == []
        assert [p.id for p in u.social_posts.due(now + timedelta(hours=2), 10)] == [post.id]
    with uow(a) as u:
        loaded = u.social_posts.get(post.id)
        assert loaded and loaded.images == ("https://img/a.jpg",) and loaded.status is PostStatus.SCHEDULED
        assert u.shops.get(a).networks_connected() == ["facebook", "instagram"]
        loaded.record_results(
            [NetworkResult("facebook", "P1_1", "https://fb/1"), NetworkResult("instagram", error="x")], now
        )
        u.social_posts.save(loaded)
        u.commit()
    with uow(a) as u:
        again = u.social_posts.get(post.id)
        assert again.status is PostStatus.PARTIAL and again.results[1].error == "x"
        assert [p.id for p in u.social_posts.search(limit=5)] == [post.id]
    with uow(b) as u:  # another shop sees nothing (row-level security)
        assert u.social_posts.get(post.id) is None and u.social_posts.search(limit=5) == []
    with uow(a) as u:
        u.social_posts.delete(post.id)
        u.commit()
