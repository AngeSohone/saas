"""The owner's own Facebook Page and Instagram account through the Graph API, with the Page's access token
(from their sign-in): publish a post (text, photos, link), read the comments under the latest posts, reply.
The sandbox keeps everything in memory for development."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from marketing.application.ports import ChannelUnavailable
from marketing.domain.model import ShopProfile
from marketing.domain.social_posts import Comment, NetworkResult, SocialPost

log = logging.getLogger(__name__)
POSTS_READ = 10  # latest posts whose comments are read
COMMENTS_PER_POST = 25


def _when(value: str | None) -> datetime:
    try:
        return datetime.fromisoformat((value or "").replace("+0000", "+00:00"))
    except ValueError:
        return datetime.now(UTC)


class MetaPageClient:
    sandbox = False

    def __init__(self, version: str = "v21.0", client: httpx.Client | None = None) -> None:
        self._base = f"https://graph.facebook.com/{version}"
        self._client = client or httpx.Client(timeout=30)

    # -- one call ------------------------------------------------------------------------------------------
    def _call(self, method: str, path: str, token: str, **fields: Any) -> dict[str, Any]:
        try:
            if method == "GET":
                r = self._client.get(f"{self._base}/{path}", params={**fields, "access_token": token})
            else:
                r = self._client.post(f"{self._base}/{path}", data={**fields, "access_token": token})
        except httpx.HTTPError as e:
            raise ChannelUnavailable(f"Meta is unreachable: {e.__class__.__name__}") from e
        try:
            body = r.json()
        except ValueError:
            body = {}
        if r.status_code >= 400 or "error" in body:
            error = (body.get("error") or {}) if isinstance(body, dict) else {}
            if error.get("code") == 190:  # the Page token was revoked or expired
                raise ChannelUnavailable("the Facebook connection expired: the owner reconnects")
            raise _Refused(str(error.get("message") or f"HTTP {r.status_code}")[:200])
        return body if isinstance(body, dict) else {}

    # -- publishing ----------------------------------------------------------------------------------------
    def publish(self, shop: ShopProfile, token: str, post: SocialPost) -> list[NetworkResult]:
        out = []
        for network in post.networks:
            try:
                if network == "facebook":
                    out.append(self._facebook(shop, token, post))
                elif network == "instagram":
                    out.append(self._instagram(shop, token, post))
            except _Refused as e:
                out.append(NetworkResult(network, error=str(e)))
        return out

    def _facebook(self, shop: ShopProfile, token: str, post: SocialPost) -> NetworkResult:
        page = shop.page_id or ""
        if not post.images:
            fields: dict[str, Any] = {"message": post.text}
            if post.link:
                fields["link"] = post.link
            made = self._call("POST", f"{page}/feed", token, **fields)
        elif len(post.images) == 1:
            made = self._call("POST", f"{page}/photos", token, url=post.images[0], caption=post.caption)
        else:
            media = {}
            for n, url in enumerate(post.images):
                uploaded = self._call("POST", f"{page}/photos", token, url=url, published="false")
                media[f"attached_media[{n}]"] = json.dumps({"media_fbid": uploaded["id"]})
            made = self._call("POST", f"{page}/feed", token, message=post.caption, **media)
        post_id = str(made.get("post_id") or made.get("id") or "")
        return NetworkResult("facebook", post_id, f"https://www.facebook.com/{post_id}" if post_id else None)

    def _instagram(self, shop: ShopProfile, token: str, post: SocialPost) -> NetworkResult:
        account = shop.instagram_id or ""
        if len(post.images) == 1:
            container = self._call(
                "POST", f"{account}/media", token, image_url=post.images[0], caption=post.caption
            )
        else:
            children = [
                self._call("POST", f"{account}/media", token, image_url=u, is_carousel_item="true")["id"]
                for u in post.images
            ]
            container = self._call(
                "POST",
                f"{account}/media",
                token,
                media_type="CAROUSEL",
                children=",".join(children),
                caption=post.caption,
            )
        made = self._call("POST", f"{account}/media_publish", token, creation_id=container["id"])
        media_id = str(made.get("id") or "")
        link = None
        if media_id:
            try:
                link = self._call("GET", media_id, token, fields="permalink").get("permalink")
            except (_Refused, ChannelUnavailable):
                link = None  # published anyway: the link is a nicety
        return NetworkResult("instagram", media_id, link)

    # -- comments ------------------------------------------------------------------------------------------
    def comments(self, shop: ShopProfile, token: str, networks: list[str], limit: int) -> list[Comment]:
        found: list[Comment] = []
        if "facebook" in networks and shop.page_id:
            found += self._facebook_comments(shop, token)
        if "instagram" in networks and shop.instagram_id:
            found += self._instagram_comments(shop, token)
        found.sort(key=lambda c: c.created_at, reverse=True)
        return found[:limit]

    def _facebook_comments(self, shop: ShopProfile, token: str) -> list[Comment]:
        fields = (
            f"id,message,comments.limit({COMMENTS_PER_POST}){{id,message,created_time,from{{id,name}},"
            "comments.limit(10){id,from{id,name}}}"
        )
        data = self._call(
            "GET", f"{shop.page_id}/published_posts", token, fields=fields, limit=POSTS_READ
        ).get("data", [])
        out = []
        for post in data:
            excerpt = str(post.get("message") or "")[:80]
            for c in (post.get("comments") or {}).get("data", []):
                replies = (c.get("comments") or {}).get("data", [])
                mine = [r for r in replies if (r.get("from") or {}).get("id") == shop.page_id]
                out.append(
                    Comment(
                        id=str(c["id"]),
                        network="facebook",
                        post_id=str(post["id"]),
                        post_excerpt=excerpt,
                        author=str((c.get("from") or {}).get("name") or "?"),
                        text=str(c.get("message") or ""),
                        created_at=_when(c.get("created_time")),
                        replied=bool(mine),
                    )
                )
        return [c for c in out if c.text]

    def _instagram_comments(self, shop: ShopProfile, token: str) -> list[Comment]:
        fields = (
            f"id,caption,comments.limit({COMMENTS_PER_POST}){{id,text,username,timestamp,"
            "replies{id,username}}"
        )
        data = self._call("GET", f"{shop.instagram_id}/media", token, fields=fields, limit=POSTS_READ).get(
            "data", []
        )
        me = (shop.instagram_name or "").lower()
        out = []
        for media in data:
            excerpt = str(media.get("caption") or "")[:80]
            for c in (media.get("comments") or {}).get("data", []):
                replies = (c.get("replies") or {}).get("data", [])
                mine = [r for r in replies if me and str(r.get("username", "")).lower() == me]
                if me and str(c.get("username", "")).lower() == me:
                    continue  # the account's own reply
                out.append(
                    Comment(
                        id=str(c["id"]),
                        network="instagram",
                        post_id=str(media["id"]),
                        post_excerpt=excerpt,
                        author=str(c.get("username") or "?"),
                        text=str(c.get("text") or ""),
                        created_at=_when(c.get("timestamp")),
                        replied=bool(mine),
                    )
                )
        return out

    def reply(self, shop: ShopProfile, token: str, network: str, comment_id: str, text: str) -> str:
        edge = "comments" if network == "facebook" else "replies"
        try:
            return str(self._call("POST", f"{comment_id}/{edge}", token, message=text).get("id", ""))
        except _Refused as e:
            raise ChannelUnavailable(str(e)) from e


class _Refused(Exception):
    """Meta answered with an error: the message is shown to the owner."""


class SandboxPageClient:
    """Dev: nothing leaves Gnango. A few comments to answer, and replies are remembered."""

    sandbox = True

    def __init__(self) -> None:
        self.published: list[SocialPost] = []
        self.replies: dict[str, list[str]] = {}

    def publish(self, shop: ShopProfile, token: str, post: SocialPost) -> list[NetworkResult]:
        self.published.append(post)
        return [NetworkResult(n, f"sandbox-{n}-{str(post.id)[-6:]}", None) for n in post.networks]

    def comments(self, shop: ShopProfile, token: str, networks: list[str], limit: int) -> list[Comment]:
        now = datetime.now(UTC)
        demo = [
            ("facebook", "c-fb-1", "Awa Diop", "Il est encore disponible en taille M ?", 12),
            ("facebook", "c-fb-2", "Moussa K.", "Livraison possible à Thiès ?", 95),
            ("instagram", "c-ig-1", "mode_dakar", "Magnifique ! Quel prix ?", 40),
            ("instagram", "c-ig-2", "fatou.s", "Je prends le bleu 😍", 300),
        ]
        out = [
            Comment(
                cid,
                network,
                f"post-{network}",
                "Nouvelle collection wax",
                author,
                text,
                now - timedelta(minutes=age),
                replied=cid in self.replies,
                replies=tuple(self.replies.get(cid, ())),
            )
            for network, cid, author, text, age in demo
            if network in networks
        ]
        return out[:limit]

    def reply(self, shop: ShopProfile, token: str, network: str, comment_id: str, text: str) -> str:
        self.replies.setdefault(comment_id, []).append(text)
        return f"sandbox-reply-{len(self.replies[comment_id])}"
