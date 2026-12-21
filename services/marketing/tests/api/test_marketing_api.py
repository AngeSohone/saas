from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from gnango_kernel.clock import FixedClock
from gnango_kernel.ids import new_id
from gnango_kernel.permissions import Role
from gnango_testing import AUDIENCE, ISSUER, auth_headers
from gnango_web.cache import InMemoryCache
from marketing.application.use_cases import OnProductChanged, OnShopChanged, OnSupplyReceived
from marketing.domain.model import Channel
from marketing.infrastructure.memory import InMemoryMarketingUow
from marketing.infrastructure.publishers import SandboxPublisher
from marketing.interfaces.api.app import build_app
from marketing.settings import MarketingSettings

SHOP, AWA, MOUSSA, ADMIN = new_id(), new_id(), new_id(), new_id()
VARIANT, PRODUCT, SUPPLY = new_id(), new_id(), new_id()
CLOCK = FixedClock(datetime(2026, 12, 5, tzinfo=UTC))


def ev(type_, data, subject):
    return {"id": str(new_id()), "type": type_, "shopid": str(SHOP), "subject": str(subject), "data": data}


@pytest.fixture
def client(tokens):
    uow = InMemoryMarketingUow()
    OnShopChanged(uow)(ev("account.shop.created.v1", {"name": "Awa", "currency": "XOF"}, SHOP))
    OnShopChanged(uow)(
        ev("account.subscription.changed.v1", {"features": ["social.facebook", "social.whatsapp"]}, SHOP)
    )
    OnProductChanged(uow)(
        ev(
            "catalog.product.created.v1",
            {
                "name": "Wax",
                "images": ["https://img/w.jpg"],
                "variants": [
                    {
                        "variant_id": str(VARIANT),
                        "sku": "WAX-1",
                        "prices": [{"amount": 15000, "currency": "XOF"}],
                    }
                ],
            },
            PRODUCT,
        )
    )
    OnSupplyReceived(uow, CLOCK)(
        ev("inventory.supply.received.v1", {"lines": [{"variant_id": str(VARIANT), "quantity": 5}]}, SUPPLY)
    )
    app = build_app(
        MarketingSettings(jwt_issuer=ISSUER, jwt_audience=AUDIENCE, storefront_url="https://gnango.com"),
        uow_factory=uow,
        token_verifier=tokens.verifier(),
        cache=InMemoryCache(),
        clock=CLOCK,
        publishers=dict.fromkeys(Channel, SandboxPublisher()),
    )
    with TestClient(app) as c:
        yield c


@pytest.fixture
def owner(tokens):
    return auth_headers(tokens, AWA, shop_id=SHOP, role=Role.OWNER)


@pytest.fixture
def vendor(tokens):
    return auth_headers(tokens, MOUSSA, shop_id=SHOP, role=Role.VENDOR)


@pytest.fixture
def admin(tokens):
    return {"Authorization": f"Bearer {tokens.issue(ADMIN, realm_roles=['admin'])}"}


def test_owner_sees_the_supply_campaign_and_publishes_once_channels_are_linked(client, owner, vendor, admin):
    [campaign] = client.get(f"/api/v1/campaigns?supply_id={SUPPLY}", headers=vendor).json()["items"]
    assert campaign["items"][0]["title"] == "Wax" and campaign["items"][0]["problems"] == []
    assert (
        campaign["links"][str(VARIANT)]
        == f"https://gnango.com/p/{SHOP}/{PRODUCT}?v={VARIANT}&c={campaign['id']}"
    )
    url = f"/api/v1/campaigns/{campaign['id']}/publish"
    body = {"channels": ["facebook", "whatsapp"]}
    if_match = {"If-Match": f'"{campaign["version"]}"'}

    assert client.post(url, json=body, headers=vendor | if_match).status_code == 403
    refused = client.post(url, json=body, headers=owner | if_match)
    assert refused.status_code == 422 and refused.json()["code"] == "CHANNEL_NOT_LINKED"

    assert (
        client.put(
            f"/api/v1/admin/shops/{SHOP}/channels", json={"facebook_catalog_id": "1"}, headers=owner
        ).status_code
        == 403
    )
    linked = client.put(
        f"/api/v1/admin/shops/{SHOP}/channels",
        json={"facebook_catalog_id": "111", "whatsapp_catalog_id": "222"},
        headers=admin,
    )
    assert linked.status_code == 200 and linked.json()["whatsapp_catalog_id"] == "222"
    channels = {c["channel"]: c for c in client.get("/api/v1/shop/channels", headers=owner).json()}
    assert channels["facebook"] == {
        "channel": "facebook",
        "included": True,
        "linked": True,
        "available": True,
        "sandbox": True,
    }
    assert channels["tiktok"]["included"] is False

    done = client.post(url, json=body, headers=owner | if_match)
    assert done.status_code == 200, done.text
    assert [(p["channel"], p["published"], p["sandbox"]) for p in done.json()["publications"]] == [
        ("facebook", 1, True),
        ("whatsapp", 1, True),
    ]
    assert client.post(url, json=body, headers=owner | if_match).status_code == 412


def test_prepare_campaign_for_an_older_supply(client, owner, vendor):
    older = new_id()
    body = {"supply_id": str(older), "lines": [{"variant_id": str(VARIANT), "label": "Wax", "quantity": 3}]}
    assert client.post("/api/v1/campaigns", json=body, headers=vendor).status_code == 403
    r = client.post("/api/v1/campaigns", json=body, headers=owner)
    assert r.status_code == 201 and r.json()["items"][0]["quantity"] == 3
    assert client.post("/api/v1/campaigns", json=body, headers=owner).json()["id"] == r.json()["id"]


def test_prepare_the_whole_catalogue_campaign(client, owner, vendor):
    body = {"catalog": True}
    assert client.post("/api/v1/campaigns", json=body, headers=vendor).status_code == 403
    both = client.post(
        "/api/v1/campaigns", json={"catalog": True, "product_id": str(new_id())}, headers=owner
    )
    assert both.status_code == 422  # exactly one source
    r = client.post("/api/v1/campaigns", json=body, headers=owner)
    assert r.status_code == 201, r.text
    assert r.json()["catalog"] is True and r.json()["items"]
    assert client.post("/api/v1/campaigns", json=body, headers=owner).json()["id"] == r.json()["id"]


def test_the_owner_proves_and_links_a_catalogue_by_signing_in_to_facebook(client, owner, vendor):
    base = "/api/v1/shop/social-accounts"
    assert client.get(base, headers=vendor).status_code == 403
    assert client.post(f"{base}/connect", json={"provider": "meta"}, headers=vendor).status_code == 403
    current = client.get(base, headers=owner)
    assert current.status_code == 200 and current.json()["verified_channels"] == []
    etag = current.headers["ETag"]

    # 1. where to send the browser (the dev sandbox skips the network and comes straight back)
    start = client.post(f"{base}/connect", json={"provider": "meta"}, headers=owner)
    assert start.status_code == 200
    url = start.json()["authorize_url"]
    assert url.startswith("http://localhost:5173/connect/callback?code=sandbox&state=")
    state = url.split("state=")[1]

    # 2. the network sent the owner back with a code and the state
    forged = client.post(f"{base}/connect/callback", json={"code": "sandbox", "state": "x.y"}, headers=owner)
    assert forged.status_code == 422 and forged.json()["code"] == "SOCIAL_LOGIN_REFUSED"
    shown = client.post(f"{base}/connect/callback", json={"code": "sandbox", "state": state}, headers=owner)
    assert shown.status_code == 200
    options = shown.json()["options"]
    assert [o["id"] for o in options] == ["1234567890", "2234567890"]
    assert options[0]["channels"] == ["facebook", "whatsapp"]
    ticket = shown.json()["ticket"]

    # 3. choose one (If-Match required; only what step 2 listed)
    body = {"ticket": ticket, "account_id": "1234567890", "channels": ["facebook", "whatsapp"]}
    assert client.post(f"{base}/link", json=body, headers=owner).status_code == 428
    other = {**body, "account_id": "9999999999"}
    refused = client.post(f"{base}/link", json=other, headers=owner | {"If-Match": etag})
    assert refused.status_code == 422 and refused.json()["code"] == "SOCIAL_LOGIN_REFUSED"
    linked = client.post(f"{base}/link", json=body, headers=owner | {"If-Match": etag})
    assert linked.status_code == 200
    out = linked.json()
    assert out["facebook_catalog_id"] == out["whatsapp_catalog_id"] == "1234567890"
    assert out["verified_channels"] == ["facebook", "whatsapp"]
    assert client.post(f"{base}/link", json=body, headers=owner | {"If-Match": etag}).status_code == 412

    # unlink one channel
    removed = client.delete(f"{base}/whatsapp", headers=owner | {"If-Match": linked.headers["ETag"]})
    assert removed.status_code == 200
    assert removed.json()["whatsapp_catalog_id"] is None and removed.json()["verified_channels"] == [
        "facebook"
    ]


def test_the_owner_stores_the_whatsapp_group_to_test_posts_in(client, owner, vendor):
    url = "/api/v1/shop/whatsapp-group"
    link = "https://chat.whatsapp.com/EBFJBBZ4ft968BctaiY0xO?s=sh&p=i&iam=2"
    assert client.put(url, json={"link": link}, headers=vendor).status_code == 403
    assert client.get("/api/v1/shop/social-accounts", headers=owner).json()["whatsapp_group_link"] is None

    saved = client.put(url, json={"link": f"  {link} "}, headers=owner)
    assert saved.status_code == 200 and saved.json()["whatsapp_group_link"] == link
    assert client.get("/api/v1/shop/social-accounts", headers=owner).json()["whatsapp_group_link"] == link

    for bad in (
        "http://chat.whatsapp.com/EBFJBBZ4ft968BctaiY0xO",
        "https://evil.example/EBFJBBZ4ft968BctaiY0xO",
    ):
        refused = client.put(url, json={"link": bad}, headers=owner)
        assert refused.status_code == 422 and refused.json()["code"] == "INVALID_SOCIAL_ACCOUNT"

    cleared = client.put(url, json={"link": ""}, headers=owner)
    assert cleared.status_code == 200 and cleared.json()["whatsapp_group_link"] is None


def test_an_admin_sets_the_whatsapp_channel_and_the_other_network_pages(client, admin, owner):
    body = {
        "whatsapp_channel_id": "https://whatsapp.com/channel/0029VaAbCdEfGhIj",
        "social_profiles": {
            "instagram": "@boutique.awa",
            "tiktok": "https://www.tiktok.com/@boutique.awa",
            "youtube": "",
        },
    }
    put = client.put(f"/api/v1/admin/shops/{SHOP}/channels", json=body, headers=admin)
    assert put.status_code == 200
    out = put.json()
    assert out["whatsapp_channel_id"] == body["whatsapp_channel_id"]
    assert out["social_profiles"] == {
        "instagram": "@boutique.awa",
        "tiktok": "https://www.tiktok.com/@boutique.awa",
    }
    assert (
        client.get("/api/v1/shop/social-accounts", headers=owner).json()["social_profiles"]
        == out["social_profiles"]
    )
    for bad in (
        {"social_profiles": {"instagram": "https://evil.example/instagram.com"}},
        {"social_profiles": {"myspace": "@x"}},
        {"whatsapp_channel_id": "not a channel!"},
    ):
        assert client.put(f"/api/v1/admin/shops/{SHOP}/channels", json=bad, headers=admin).status_code == 422


def test_a_shops_meta_token_is_set_by_an_admin_sealed_and_never_returned(client, admin, owner):
    token = "EAABwzLixnjYBO-shop-token-a1b2"
    url = f"/api/v1/admin/shops/{SHOP}/channels"
    assert client.get("/api/v1/shop/social-accounts", headers=owner).json()["meta_token_set"] is False
    put = client.put(url, json={"facebook_catalog_id": "111", "meta_access_token": token}, headers=admin)
    assert put.status_code == 200
    out = put.json()
    assert out["meta_token_set"] is True and out["meta_token_hint"] == "…a1b2"
    assert "meta_access_token" not in out and token not in put.text
    assert token not in client.get("/api/v1/shop/social-accounts", headers=owner).text
    # leaving the field out keeps the token; an empty value removes it; junk is refused
    kept = client.put(url, json={"facebook_catalog_id": "111"}, headers=admin).json()
    assert kept["meta_token_set"] is True
    bad = client.put(url, json={"meta_access_token": "not a token!"}, headers=admin)
    assert bad.status_code == 422
    cleared = client.put(
        url, json={"facebook_catalog_id": "111", "meta_access_token": ""}, headers=admin
    ).json()
    assert cleared["meta_token_set"] is False and cleared["meta_token_hint"] is None


def test_the_owner_connects_a_page_writes_schedules_publishes_and_answers_comments(client, owner, vendor):
    space = "/api/v1/social/space"
    assert client.get(space, headers=vendor).status_code == 403
    assert client.get(space, headers=owner).json()["connected"] == []

    # nothing can go out before the Page is connected, but a draft can be kept
    post = {"text": "Nouveau wax !", "images": ["https://img/w.jpg"], "networks": ["facebook", "instagram"]}
    refused = client.post("/api/v1/social/posts", json=post | {"publish_now": True}, headers=owner)
    assert refused.status_code == 422 and refused.json()["code"] == "PAGE_NOT_CONNECTED"
    draft = client.post("/api/v1/social/posts", json=post, headers=owner)
    assert draft.status_code == 201 and draft.json()["status"] == "draft"

    # connect: sign in (sandbox), choose the Page
    start = client.post(
        "/api/v1/shop/social-accounts/connect", json={"provider": "meta_pages"}, headers=owner
    )
    state = start.json()["authorize_url"].split("state=")[1]
    shown = client.post(
        "/api/v1/shop/social-accounts/connect/callback",
        json={"code": "sandbox", "state": state},
        headers=owner,
    ).json()
    assert shown["options"][0]["detail"] == "Instagram @awa_wax"
    link = "/api/v1/social/page/link"
    assert (
        client.post(link, json={"ticket": shown["ticket"], "account_id": "other"}, headers=owner).status_code
        == 422
    )
    connected = client.post(link, json={"ticket": shown["ticket"], "account_id": "page-1"}, headers=owner)
    assert connected.json()["connected"] == ["facebook", "instagram"]
    assert "sandbox-page-token" not in connected.text

    # Instagram needs a photo; a past time is refused; scheduling and publishing now work
    bad = client.post("/api/v1/social/posts", json={"text": "x", "networks": ["instagram"]}, headers=owner)
    assert bad.status_code == 422 and bad.json()["code"] == "INVALID_POST"
    past = client.post(
        "/api/v1/social/posts", json=post | {"scheduled_at": "2026-12-01T10:00:00Z"}, headers=owner
    )
    assert past.status_code == 422
    later = client.post(
        "/api/v1/social/posts", json=post | {"scheduled_at": "2026-12-20T10:00:00Z"}, headers=owner
    )
    assert later.json()["status"] == "scheduled"
    sent = client.post("/api/v1/social/posts", json=post | {"publish_now": True}, headers=owner).json()
    assert sent["status"] == "published" and {r["network"] for r in sent["results"]} == {
        "facebook",
        "instagram",
    }
    assert client.delete(f"/api/v1/social/posts/{sent['id']}", headers=owner).status_code == 422

    # the draft is edited and sent; the scheduled one is deleted
    edited = client.put(
        f"/api/v1/social/posts/{draft.json()['id']}",
        json=post | {"publish_now": True, "text": "Édité"},
        headers=owner,
    )
    assert edited.json()["status"] == "published" and edited.json()["text"] == "Édité"
    assert client.delete(f"/api/v1/social/posts/{later.json()['id']}", headers=owner).status_code == 204
    listed = client.get("/api/v1/social/posts", headers=owner).json()
    assert [p["status"] for p in listed] == ["published", "published"]

    # comments, and an answer
    comments = client.get("/api/v1/social/comments", headers=owner).json()
    assert len(comments) == 4 and comments[0]["replied"] is False
    reply = {"network": comments[0]["network"], "comment_id": comments[0]["id"], "text": "Oui, en stock !"}
    assert client.post("/api/v1/social/comments/reply", json=reply, headers=vendor).status_code == 403
    assert client.post("/api/v1/social/comments/reply", json=reply, headers=owner).status_code == 204
    again = client.get("/api/v1/social/comments", headers=owner).json()
    assert next(c for c in again if c["id"] == comments[0]["id"])["replied"] is True

    assert client.delete("/api/v1/social/page", headers=owner).json()["connected"] == []
