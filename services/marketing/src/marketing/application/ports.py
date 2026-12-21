from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol, Self
from uuid import UUID

from marketing.domain.model import Campaign, CampaignItem, Channel, ProductRef, ShopProfile
from marketing.domain.social_posts import Comment, NetworkResult, SocialPost


class CampaignRepository(Protocol):
    def get(self, campaign_id: UUID) -> Campaign | None: ...
    def for_supply(self, supply_id: UUID) -> Campaign | None: ...
    def for_product(self, product_id: UUID) -> Campaign | None: ...
    def for_catalog(self) -> Campaign | None: ...
    def add(self, campaign: Campaign) -> None: ...
    def save(self, campaign: Campaign) -> None: ...
    def search(self, *, after: UUID | None, limit: int) -> list[Campaign]: ...


class ProductRepository(Protocol):
    def get(self, product_id: UUID, *, lock: bool = False) -> ProductRef | None: ...
    def by_variant(self, variant_id: UUID) -> ProductRef | None: ...
    def active(self, limit: int) -> list[ProductRef]:
        """The shop's active products, by name."""
        ...

    def upsert(self, product: ProductRef) -> None: ...


class ShopRepository(Protocol):
    def get(self, shop_id: UUID) -> ShopProfile | None: ...
    def lock(self, shop_id: UUID) -> ShopProfile:
        """The profile, created empty if missing, locked until commit: concurrent projections of one
        shop (name from account.shop.*, features from account.subscription.*) never overwrite each other."""
        ...

    def upsert(self, shop: ShopProfile) -> None: ...
    def expiring_tiktok_tokens(self, before: datetime) -> list[UUID]:
        """Shops whose TikTok access token ends before `before` (to refresh). Needs a system unit of work."""
        ...

    def expiring_tokens(self, before: datetime) -> list[UUID]:
        """Shops whose sign-in token expires before `before` (to renew). Needs a system unit of work."""
        ...

    def holders_of(self, external_ids: set[str]) -> set[UUID]:
        """Shops already linked to one of these catalogue / TikTok shop ids. Needs a system unit of work:
        it looks across every shop."""
        ...


@dataclass(frozen=True)
class PublishResult:
    published: dict[str, str] = field(default_factory=dict)  # variant id -> id on the social shop
    failed: dict[str, str] = field(default_factory=dict)  # variant id -> reason


@dataclass(frozen=True)
class Post:
    """One product as a social shop receives it; `link` is its payment page on Gnango."""

    item: CampaignItem
    link: str
    known_id: str | None = None  # its id on the social shop from an earlier publication: update, not create


class SocialPublisher(Protocol):
    """Adapter per channel (Meta catalogue API, TikTok Shop API, or the dev sandbox)."""

    sandbox: bool

    def publish(
        self, channel: Channel, target_id: str, shop: ShopProfile, posts: list[Post]
    ) -> PublishResult: ...


class SocialPostRepository(Protocol):
    def get(self, post_id: UUID) -> SocialPost | None: ...
    def add(self, post: SocialPost) -> None: ...
    def save(self, post: SocialPost) -> None: ...
    def delete(self, post_id: UUID) -> None: ...
    def search(self, *, limit: int) -> list[SocialPost]:
        """The shop's posts, newest first."""
        ...

    def due(self, now: datetime, limit: int) -> list[SocialPost]:
        """Scheduled posts whose time has come (a system unit of work: of every shop)."""
        ...


class PageClient(Protocol):
    """The shop's own Facebook Page and Instagram account: publish, read the comments, reply."""

    sandbox: bool

    def publish(self, shop: ShopProfile, token: str, post: SocialPost) -> list[NetworkResult]: ...
    def comments(self, shop: ShopProfile, token: str, networks: list[str], limit: int) -> list[Comment]: ...
    def reply(self, shop: ShopProfile, token: str, network: str, comment_id: str, text: str) -> str: ...


class SecretBox(Protocol):
    """Seals the shops' network access tokens at rest (Fernet keys from settings; Vault in production)."""

    def seal(self, plaintext: str) -> str: ...

    def open(self, sealed: str) -> str | None: ...


class ChannelUnavailable(Exception):
    """The platform has no working adapter for this channel (credentials missing, API not wired yet)."""


@dataclass(frozen=True)
class SocialOption:
    """An account the person who signed in administers, and which of the shop's channels it can feed."""

    id: str
    name: str
    detail: str
    channels: tuple[str, ...]  # Channel values


@dataclass(frozen=True)
class SocialSession:
    """What a sign-in produced: the accounts the person administers, and `grant`, the network's user token
    (empty when the network needs none afterwards). The grant only ever travels sealed inside the ticket."""

    options: list[SocialOption]
    grant: str = ""


@dataclass(frozen=True)
class LongLivedToken:
    """The shop's own publishing token: the short user token exchanged for one that lasts weeks."""

    token: str
    expires_at: datetime


#: what `SocialLogin.share` can answer
SHARED = "done"  # Gnango's business can now publish into the account
SHARE_MANUAL = "manual"  # not possible automatically: the owner must share it (or Gnango isn't set up for it)
SHARE_NOT_NEEDED = "not_needed"  # the network's authorisation already covers publishing


class SocialLoginFailed(Exception):
    """The network refused the code (expired, already used) or answered with an error."""


class SocialLogin(Protocol):
    """Sign in with a network (Facebook / TikTok) to prove which catalogue or shop belongs to the person.
    No user token is ever kept or returned: only the ids they administer leave this port."""

    def authorize_url(self, *, state: str, redirect_uri: str) -> str: ...
    def accounts(self, *, code: str, redirect_uri: str) -> SocialSession: ...
    def long_lived_token(self, *, grant: str, now: datetime) -> LongLivedToken | None:
        """Exchange the sign-in token (or a still-valid long-lived one, to renew it) for a long-lived token
        that publishes for this shop. None when the network keeps no token (TikTok for now) or refuses."""
        ...

    def share(self, *, grant: str, account_id: str) -> str:
        """Let Gnango's business publish into the chosen account (SHARED, SHARE_MANUAL or SHARE_NOT_NEEDED).
        Never raises: a refusal is SHARE_MANUAL."""
        ...


class Sealer(Protocol):
    """Encrypts a short-lived secret so it can ride in the ticket without the browser reading it."""

    def seal(self, secret: str) -> str: ...
    def open(self, sealed: str, *, ttl_seconds: int) -> str | None: ...


class Signer(Protocol):
    """Signs short-lived values (login state, selection ticket) so nothing is stored between the steps."""

    def sign(self, payload: dict[str, Any], *, ttl_seconds: int) -> str: ...
    def verify(self, token: str) -> dict[str, Any] | None:
        """The payload, or None when forged, tampered with or expired."""
        ...


class MarketingUnitOfWork(Protocol):
    campaigns: CampaignRepository
    products: ProductRepository
    shops: ShopRepository
    social_posts: SocialPostRepository

    def __enter__(self) -> Self: ...
    def __exit__(self, *exc: object) -> None: ...
    def commit(self) -> None: ...
    def inbox_seen(self, message_id: str, consumer: str) -> bool: ...
    def mark_inbox(self, message_id: str, consumer: str, message_type: str) -> None: ...


class UowFactory(Protocol):
    def __call__(self, shop_id: UUID | None = None, *, system: bool = False) -> MarketingUnitOfWork: ...
