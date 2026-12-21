"""The owner's social space: write a post once, publish it now or later on the shop's Facebook Page and
Instagram account, read the comments under the latest posts and answer them.

Owner-only (`CAMPAIGNS_PUBLISH`): what goes out is public and speaks for the shop.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from gnango_kernel.clock import Clock
from gnango_kernel.errors import DomainError, NotFound
from gnango_kernel.permissions import Actor, Permission

from marketing.application.ports import ChannelUnavailable, PageClient, Sealer, SecretBox, Signer
from marketing.application.social_login import TICKET_TTL, SocialLoginRefused
from marketing.application.use_cases import UowFactory
from marketing.domain.model import ShopProfile
from marketing.domain.social_posts import Comment, InvalidPost, NetworkResult, PostStatus, SocialPost

log = logging.getLogger(__name__)
REPLY_MAX = 1000
_ID = re.compile(r"^[0-9A-Za-z_\-]{1,80}$")


class PageNotConnected(DomainError):
    code = "PAGE_NOT_CONNECTED"


class PostLocked(DomainError):
    code = "POST_NOT_EDITABLE"


def _token(secrets: SecretBox, shop: ShopProfile) -> str:
    opened = secrets.open(shop.page_token_sealed) if shop.page_token_sealed else None
    if not opened or not shop.page_id:
        raise PageNotConnected("connect your Facebook Page first")
    return opened


def _send(client: PageClient, secrets: SecretBox, shop: ShopProfile, post: SocialPost, now: datetime) -> None:
    """Publish on each network and keep what happened, per network: one refusal never hides the other."""
    connected = shop.networks_connected()
    missing = [n for n in post.networks if n not in connected]
    try:
        token = _token(secrets, shop)
        sendable = SocialPost(
            **{**post.__dict__, "networks": tuple(n for n in post.networks if n in connected)}
        )
        done = client.publish(shop, token, sendable) if sendable.networks else []
    except (ChannelUnavailable, PageNotConnected) as e:
        done = [NetworkResult(n, error=str(e)[:200]) for n in post.networks if n in connected]
    done += [NetworkResult(n, error="this network is not connected") for n in missing]
    post.record_results(done, now)


@dataclass(frozen=True)
class ComposePost:
    uow: UowFactory
    clock: Clock
    secrets: SecretBox
    client: PageClient

    def __call__(
        self,
        actor: Actor,
        *,
        text: str,
        images: list[str],
        networks: list[str],
        link: str | None = None,
        product_id: UUID | None = None,
        scheduled_at: datetime | None = None,
        publish_now: bool = False,
    ) -> SocialPost:
        actor.require(Permission.CAMPAIGNS_PUBLISH)
        now = self.clock.now()
        post = SocialPost.compose(
            shop_id=actor.shop_id,
            text=text,
            images=images,
            networks=networks,
            now=now,
            by=actor.user_id,
            link=link,
            product_id=product_id,
            scheduled_at=scheduled_at,
        )
        with self.uow(actor.shop_id) as uow:
            shop = uow.shops.lock(actor.shop_id)
            if (publish_now or scheduled_at) and not set(post.networks) <= set(shop.networks_connected()):
                raise PageNotConnected("connect the Facebook Page (and Instagram) before publishing")
            if publish_now:
                _send(self.client, self.secrets, shop, post, now)
            uow.social_posts.add(post)
            uow.commit()
            return post


@dataclass(frozen=True)
class UpdatePost:
    """Change a draft or scheduled post, or send it now."""

    uow: UowFactory
    clock: Clock
    secrets: SecretBox
    client: PageClient

    def __call__(
        self,
        actor: Actor,
        post_id: UUID,
        *,
        text: str,
        images: list[str],
        networks: list[str],
        link: str | None,
        scheduled_at: datetime | None,
        publish_now: bool,
    ) -> SocialPost:
        actor.require(Permission.CAMPAIGNS_PUBLISH)
        now = self.clock.now()
        with self.uow(actor.shop_id) as uow:
            current = uow.social_posts.get(post_id)
            if current is None:
                raise NotFound("post not found")
            if not current.can_change():
                raise PostLocked("a published post cannot be changed here")
            fresh = SocialPost.compose(
                shop_id=actor.shop_id,
                text=text,
                images=images,
                networks=networks,
                now=now,
                by=current.created_by,
                link=link,
                product_id=current.product_id,
                scheduled_at=scheduled_at,
            )
            shop = uow.shops.lock(actor.shop_id)
            if (publish_now or scheduled_at) and not set(fresh.networks) <= set(shop.networks_connected()):
                raise PageNotConnected("connect the Facebook Page (and Instagram) before publishing")
            for name in ("text", "images", "networks", "link", "status", "scheduled_at"):
                setattr(current, name, getattr(fresh, name))
            current.results = []
            if publish_now:
                _send(self.client, self.secrets, shop, current, now)
            uow.social_posts.save(current)
            uow.commit()
            return current


@dataclass(frozen=True)
class ListPosts:
    uow: UowFactory

    def __call__(self, actor: Actor, limit: int = 50) -> list[SocialPost]:
        actor.require(Permission.CAMPAIGNS_PUBLISH)
        with self.uow(actor.shop_id) as uow:
            return uow.social_posts.search(limit=limit)


@dataclass(frozen=True)
class DeletePost:
    """Drafts, scheduled and failed posts. A published post is deleted on the network itself."""

    uow: UowFactory

    def __call__(self, actor: Actor, post_id: UUID) -> None:
        actor.require(Permission.CAMPAIGNS_PUBLISH)
        with self.uow(actor.shop_id) as uow:
            post = uow.social_posts.get(post_id)
            if post is None:
                raise NotFound("post not found")
            if not post.can_change():
                raise PostLocked("a published post cannot be deleted here")
            uow.social_posts.delete(post_id)
            uow.commit()


@dataclass(frozen=True)
class PublishDuePosts:
    """Periodic job (every minute): the scheduled posts whose time has come."""

    uow: UowFactory
    clock: Clock
    secrets: SecretBox
    client: PageClient

    def __call__(self) -> int:
        now = self.clock.now()
        with self.uow(system=True) as everyone:
            due = [(p.id, p.shop_id) for p in everyone.social_posts.due(now, 50)]
        sent = 0
        for post_id, shop_id in due:
            with self.uow(shop_id) as uow:
                post = uow.social_posts.get(post_id)
                if post is None or post.status is not PostStatus.SCHEDULED:
                    continue
                shop = uow.shops.lock(shop_id)
                _send(self.client, self.secrets, shop, post, now)
                uow.social_posts.save(post)
                uow.commit()
                sent += 1
        return sent


@dataclass(frozen=True)
class ListComments:
    uow: UowFactory
    secrets: SecretBox
    client: PageClient

    def __call__(self, actor: Actor, limit: int = 60) -> list[Comment]:
        actor.require(Permission.CAMPAIGNS_PUBLISH)
        with self.uow(actor.shop_id) as uow:
            shop = uow.shops.get(actor.shop_id)
        if shop is None or not shop.networks_connected():
            return []
        return self.client.comments(shop, _token(self.secrets, shop), shop.networks_connected(), limit)


@dataclass(frozen=True)
class ReplyToComment:
    uow: UowFactory
    secrets: SecretBox
    client: PageClient

    def __call__(self, actor: Actor, *, network: str, comment_id: str, text: str) -> str:
        actor.require(Permission.CAMPAIGNS_PUBLISH)
        text = (text or "").strip()
        if not text or len(text) > REPLY_MAX:
            raise InvalidPost(f"a reply has 1 to {REPLY_MAX} characters", field="text")
        if not _ID.match(comment_id):
            raise InvalidPost("unknown comment", field="comment_id")
        with self.uow(actor.shop_id) as uow:
            shop = uow.shops.get(actor.shop_id)
        if shop is None or network not in shop.networks_connected():
            raise PageNotConnected("this network is not connected")
        return self.client.reply(shop, _token(self.secrets, shop), network, comment_id, text)


@dataclass(frozen=True)
class LinkPage:
    """Step 3 of the Page sign-in: the owner chose one of the Pages the network showed them. The Page's own
    token (read at sign-in, travelling sealed in the ticket) is sealed again for storage."""

    uow: UowFactory
    signer: Signer
    sealer: Sealer
    secrets: SecretBox

    def __call__(self, actor: Actor, *, ticket: str, account_id: str) -> ShopProfile:
        actor.require(Permission.CHANNELS_MANAGE)
        claims = self.signer.verify(ticket)
        if (
            not claims
            or claims.get("k") != "ticket"
            or claims.get("provider") != "meta_pages"
            or claims.get("shop") != str(actor.shop_id)
            or claims.get("user") != str(actor.user_id)
        ):
            raise SocialLoginRefused("this selection expired: sign in again")
        if account_id not in (claims.get("ids") or {}):
            raise SocialLoginRefused("that Page was not among those you administer")
        sealed = str(claims.get("grant") or "")
        grant = self.sealer.open(sealed, ttl_seconds=TICKET_TTL) if sealed else None
        pages: dict[str, Any] = json.loads(grant) if grant else {}
        page = pages.get(account_id)
        if not page:
            raise SocialLoginRefused("that Page was not among those you administer")
        with self.uow(actor.shop_id) as uow:
            shop = uow.shops.lock(actor.shop_id)
            shop.connect_page(
                page_id=account_id,
                page_name=str(page.get("n") or account_id),
                sealed_token=self.secrets.seal(str(page["t"])),
                instagram_id=page.get("ig") or None,
                instagram_name=page.get("in") or None,
            )
            uow.shops.upsert(shop)
            uow.commit()
            return shop


@dataclass(frozen=True)
class DisconnectPage:
    uow: UowFactory

    def __call__(self, actor: Actor) -> ShopProfile:
        actor.require(Permission.CHANNELS_MANAGE)
        with self.uow(actor.shop_id) as uow:
            shop = uow.shops.lock(actor.shop_id)
            shop.disconnect_page()
            uow.shops.upsert(shop)
            uow.commit()
            return shop


@dataclass(frozen=True)
class GetSocialSpace:
    """What the space shows before anything is written: which networks are connected."""

    uow: UowFactory

    def __call__(self, actor: Actor) -> ShopProfile:
        actor.require(Permission.CAMPAIGNS_PUBLISH)
        with self.uow(actor.shop_id) as uow:
            return uow.shops.lock(actor.shop_id)
