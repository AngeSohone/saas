import json
from datetime import UTC, datetime

import httpx
import pytest
from gnango_kernel.ids import new_id
from marketing.application.ports import ChannelUnavailable
from marketing.domain.model import ShopProfile
from marketing.domain.social_posts import InvalidPost, PostStatus, SocialPost
from marketing.infrastructure.pages import MetaPageClient

NOW = datetime(2026, 12, 5, tzinfo=UTC)
SHOP = ShopProfile(shop_id=new_id())
SHOP.connect_page(
    page_id="P1", page_name="Awa", sealed_token="x", instagram_id="I1", instagram_name="awa_wax"
)


def post(images=("https://img/a.jpg",), networks=("facebook", "instagram"), link=None):
    return SocialPost.compose(
        shop_id=SHOP.shop_id, text="Bonjour", images=list(images), networks=list(networks), now=NOW,
        by=None, link=link,
    )  # fmt: skip


def client(handler):
    return MetaPageClient(client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_a_post_with_a_photo_goes_to_facebook_and_instagram_with_the_link_in_the_text():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.url.path, request.content.decode()))
        path = request.url.path
        if path.endswith("/photos"):
            return httpx.Response(200, json={"id": "ph1", "post_id": "P1_9"})
        if path.endswith("/I1/media"):
            return httpx.Response(200, json={"id": "c1"})
        if path.endswith("/media_publish"):
            return httpx.Response(200, json={"id": "m1"})
        return httpx.Response(200, json={"permalink": "https://instagram.com/p/m1"})

    out = client(handler).publish(SHOP, "tok", post(link="https://gnango.com/s/awa"))
    assert [(r.network, r.post_id) for r in out] == [("facebook", "P1_9"), ("instagram", "m1")]
    assert out[1].url == "https://instagram.com/p/m1"
    assert "gnango.com" in calls[0][1] and "access_token=tok" in calls[0][1]


def test_one_network_refusing_does_not_hide_the_other():
    def handler(request: httpx.Request) -> httpx.Response:
        if "/I1/" in request.url.path:
            return httpx.Response(
                400, json={"error": {"message": "Media ratio not supported", "code": 36000}}
            )
        return httpx.Response(200, json={"id": "P1_1"})

    out = client(handler).publish(SHOP, "tok", post())
    assert out[0].post_id == "P1_1" and out[1].post_id is None and "ratio" in (out[1].error or "")
    p = post()
    p.record_results(out, NOW)
    assert p.status is PostStatus.PARTIAL


def test_an_expired_page_token_asks_the_owner_to_reconnect():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "expired", "code": 190}})

    with pytest.raises(ChannelUnavailable, match="reconnects"):
        client(handler).publish(SHOP, "tok", post(networks=("facebook",)))


def test_comments_of_both_networks_are_merged_newest_first_and_mark_what_was_answered():
    def handler(request: httpx.Request) -> httpx.Response:
        if "published_posts" in request.url.path:
            return httpx.Response(200, json={"data": [{"id": "P1_1", "message": "Wax", "comments": {"data": [
                {"id": "c1", "message": "Prix ?", "created_time": "2026-12-05T10:00:00+0000",
                 "from": {"id": "u1", "name": "Awa"},
                 "comments": {"data": [{"id": "r1", "from": {"id": "P1"}}]}},
            ]}}]})  # fmt: skip
        return httpx.Response(200, json={"data": [{"id": "m1", "caption": "Wax", "comments": {"data": [
            {"id": "c2", "text": "Dispo ?", "username": "fatou", "timestamp": "2026-12-05T11:00:00+0000"},
            {"id": "c3", "text": "Merci", "username": "awa_wax", "timestamp": "2026-12-05T12:00:00+0000"},
        ]}}]})  # fmt: skip

    found = client(handler).comments(SHOP, "tok", ["facebook", "instagram"], 10)
    assert [c.id for c in found] == ["c2", "c1"]  # the account's own comment is not an inbox item
    assert found[1].replied is True and found[0].replied is False


def test_a_reply_goes_to_the_right_edge_of_each_network():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(200, json={"id": "r"})

    c = client(handler)
    c.reply(SHOP, "tok", "facebook", "c1", "ok")
    c.reply(SHOP, "tok", "instagram", "c2", "ok")
    assert seen[0].endswith("/c1/comments") and seen[1].endswith("/c2/replies")


def test_a_post_is_checked_before_it_can_leave():
    with pytest.raises(InvalidPost):
        post(images=(), networks=("instagram",))
    with pytest.raises(InvalidPost):
        post(images=("http://insecure/a.jpg",))
    assert json.dumps(post().caption)


def test_the_worker_publishes_scheduled_posts_once_their_time_has_come():
    from datetime import timedelta

    from cryptography.fernet import Fernet
    from gnango_kernel.clock import FixedClock
    from gnango_kernel.permissions import Actor, Role
    from marketing.application.social_posts import ComposePost, PublishDuePosts
    from marketing.infrastructure.memory import InMemoryMarketingUow
    from marketing.infrastructure.pages import SandboxPageClient
    from marketing.infrastructure.secrets import FernetSecretBox

    uow, clock, box = (
        InMemoryMarketingUow(),
        FixedClock(NOW),
        FernetSecretBox([Fernet.generate_key().decode()]),
    )
    with uow(SHOP.shop_id) as u:
        shop = u.shops.lock(SHOP.shop_id)
        shop.connect_page(page_id="P1", page_name="Awa", sealed_token=box.seal("t"), instagram_id="I1")
        u.shops.upsert(shop)
        u.commit()
    client = SandboxPageClient()
    owner = Actor.for_role(new_id(), SHOP.shop_id, Role.OWNER)
    ComposePost(uow, clock, box, client)(
        owner, text="Bientôt", images=["https://img/a.jpg"], networks=["facebook"],
        scheduled_at=NOW + timedelta(hours=1),
    )  # fmt: skip
    job = PublishDuePosts(uow, clock, box, client)
    assert job() == 0
    later = PublishDuePosts(uow, FixedClock(NOW + timedelta(hours=2)), box, client)
    assert later() == 1 and later() == 0
    assert len(client.published) == 1
