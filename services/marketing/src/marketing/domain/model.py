"""Campaigns: the products of a received supply, published as product posts on social shops (ADR-0009)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from typing import Any
from urllib.parse import urlparse
from uuid import UUID

from gnango_kernel.errors import DomainError
from gnango_kernel.events import AggregateRoot
from gnango_kernel.ids import new_id
from gnango_kernel.money import Currency, Money

from marketing.domain.events import CampaignDrafted, CampaignPublished


class Channel(StrEnum):
    FACEBOOK = "facebook"  # Facebook Shop (and Instagram Shopping): the shop's Meta commerce catalogue
    WHATSAPP = "whatsapp"  # WhatsApp Business catalogue (a Meta catalogue linked to the WhatsApp account)
    TIKTOK = "tiktok"  # TikTok Shop


FEATURE = {
    Channel.FACEBOOK: "social.facebook",
    Channel.WHATSAPP: "social.whatsapp",
    Channel.TIKTOK: "social.tiktok",
}


class ChannelNotIncluded(DomainError):
    code = "CHANNEL_NOT_INCLUDED"


class ChannelNotLinked(DomainError):
    code = "CHANNEL_NOT_LINKED"


class NothingToPublish(DomainError):
    code = "NOTHING_TO_PUBLISH"


@dataclass
class ShopProfile:
    """What marketing knows of a shop: from account events (name, currency, plan features) and the social
    accounts its owner (or a platform admin) linked (ids only: Gnango's platform credentials publish)."""

    shop_id: UUID
    name: str = ""
    currency: Currency | None = None
    features: frozenset[str] = frozenset()
    facebook_catalog_id: str | None = None
    whatsapp_catalog_id: str | None = None
    tiktok_shop_id: str | None = None
    # channels whose account the owner proved by signing in to the network (Facebook / TikTok); the others
    # were linked by a Gnango admin (support), who checked them
    login_verified: frozenset[str] = frozenset()
    # invite link of the WhatsApp group the owner tests posts in (WhatsApp cannot post in a group by API)
    whatsapp_group_link: str | None = None
    # the shop's WhatsApp Channel (broadcast): set by a Gnango admin; WhatsApp has no API to post in it, so
    # it only tells the owner where to post and links their customers to it
    whatsapp_channel_id: str | None = None
    # the shop's public pages on the other networks (network -> @handle or page link), set by a Gnango admin
    social_profiles: dict[str, str] = field(default_factory=dict)
    # the shop's Meta access token, sealed (never in clear in the domain), and its last characters to show
    meta_token_sealed: str | None = None
    meta_token_hint: str | None = None
    # when the owner's sign-in token expires (None: a token an admin set, which has no known end)
    meta_token_expires_at: datetime | None = None
    # the owner's TikTok Shop seller tokens (access + refresh, sealed together) and when the access one ends
    tiktok_token_sealed: str | None = None
    tiktok_token_expires_at: datetime | None = None
    # the owner's own Facebook Page and Instagram account (posts and comments), and the Page's access token,
    # sealed: from the same sign-in (a Page token made from a long-lived user token does not expire)
    page_id: str | None = None
    page_name: str | None = None
    instagram_id: str | None = None
    instagram_name: str | None = None
    page_token_sealed: str | None = None
    version: int = 1

    def target(self, channel: Channel) -> str | None:
        return {
            Channel.FACEBOOK: self.facebook_catalog_id,
            Channel.WHATSAPP: self.whatsapp_catalog_id,
            Channel.TIKTOK: self.tiktok_shop_id,
        }[channel]

    def includes(self, channel: Channel) -> bool:
        return FEATURE[channel] in self.features

    def link(
        self,
        *,
        facebook_catalog_id: str | None,
        whatsapp_catalog_id: str | None,
        tiktok_shop_id: str | None,
        whatsapp_channel_id: str | None = None,
        social_profiles: dict[str, str | None] | None = None,
    ) -> None:
        """Platform admin (support): sets the three ids, the WhatsApp Channel and the other pages. A
        channel whose id changed is no longer 'proved by login'."""
        before = {c: self.target(c) for c in Channel}
        self.facebook_catalog_id = _external_id(facebook_catalog_id, CATALOG_ID, "facebook_catalog_id")
        self.whatsapp_catalog_id = _external_id(whatsapp_catalog_id, CATALOG_ID, "whatsapp_catalog_id")
        self.tiktok_shop_id = _external_id(tiktok_shop_id, TIKTOK_SHOP_ID, "tiktok_shop_id")
        self.whatsapp_channel_id = _external_id(whatsapp_channel_id, CHANNEL_ID, "whatsapp_channel_id")
        self.social_profiles = clean_profiles(social_profiles or {})
        self.login_verified = frozenset(
            c for c in self.login_verified if before[Channel(c)] == self.target(Channel(c))
        )

    def set_meta_token(
        self, sealed: str | None, hint: str | None, expires_at: datetime | None = None
    ) -> None:
        self.meta_token_sealed, self.meta_token_hint = (sealed, hint) if sealed else (None, None)
        self.meta_token_expires_at = expires_at if sealed else None

    def meta_token_usable(self, now: datetime) -> bool:
        return bool(self.meta_token_sealed) and (
            self.meta_token_expires_at is None or self.meta_token_expires_at > now
        )

    def connect_page(
        self,
        *,
        page_id: str,
        page_name: str,
        sealed_token: str,
        instagram_id: str | None = None,
        instagram_name: str | None = None,
    ) -> None:
        self.page_id, self.page_name, self.page_token_sealed = page_id, page_name[:200], sealed_token
        self.instagram_id, self.instagram_name = instagram_id, (instagram_name or "")[:200] or None

    def disconnect_page(self) -> None:
        self.page_id = self.page_name = self.instagram_id = self.instagram_name = self.page_token_sealed = (
            None
        )

    def networks_connected(self) -> list[str]:
        """The networks the owner can post on and read comments from."""
        found = []
        if self.page_id and self.page_token_sealed:
            found.append("facebook")
            if self.instagram_id:
                found.append("instagram")
        return found

    def set_tiktok_token(self, sealed: str | None, expires_at: datetime | None = None) -> None:
        self.tiktok_token_sealed = sealed or None
        self.tiktok_token_expires_at = expires_at if sealed else None

    def tiktok_token_usable(self, now: datetime) -> bool:
        return bool(self.tiktok_token_sealed) and (
            self.tiktok_token_expires_at is None or self.tiktok_token_expires_at > now
        )

    def has_token_for(self, channel: Channel) -> bool:
        """The shop's own network token needed to publish on this channel is on file."""
        if channel is Channel.TIKTOK:
            return bool(self.tiktok_token_sealed)
        return bool(self.meta_token_sealed)

    def attach(self, channel: Channel, external_id: str) -> None:
        """The owner signed in to the network and chose this account: it is proved, not typed."""
        pattern, field_name = _ID_RULES[channel]
        cleaned = _external_id(external_id, pattern, field_name)
        setattr(self, field_name, cleaned)
        self.login_verified = self.login_verified | {channel.value}

    def detach(self, channel: Channel) -> None:
        setattr(self, _ID_RULES[channel][1], None)
        self.login_verified = self.login_verified - {channel.value}
        if not (self.facebook_catalog_id or self.whatsapp_catalog_id):
            self.set_meta_token(None, None)  # nothing left to publish to: the token goes too
        if channel is Channel.TIKTOK:
            self.set_tiktok_token(None)

    def set_whatsapp_group(self, link: str | None) -> None:
        cleaned = (link or "").strip() or None
        if cleaned is not None and not GROUP_LINK.fullmatch(cleaned):
            raise InvalidSocialAccount(
                "the link must be a WhatsApp group invite (https://chat.whatsapp.com/...)",
                field="whatsapp_group_link",
            )
        self.whatsapp_group_link = cleaned

    def linked_ids(self) -> set[str]:
        return {v for v in (self.facebook_catalog_id, self.whatsapp_catalog_id, self.tiktok_shop_id) if v}


#: Meta commerce catalogue ids are numbers (Commerce Manager → catalogue → settings)
CATALOG_ID = re.compile(r"\d{1,30}")
GROUP_LINK = re.compile(r"https://chat\.whatsapp\.com/[A-Za-z0-9]{10,40}(\?[A-Za-z0-9=&_.%-]{0,200})?")
#: a WhatsApp Channel: its numeric id (``120363…@newsletter``), its invite code, or its link
CHANNEL_ID = re.compile(
    r"\d{10,30}(@newsletter)?|[A-Za-z0-9]{10,40}|https://whatsapp\.com/channel/[A-Za-z0-9]{10,40}"
)
TIKTOK_SHOP_ID = re.compile(r"[A-Za-z0-9_-]{3,64}")


_ID_RULES = {
    Channel.FACEBOOK: (CATALOG_ID, "facebook_catalog_id"),
    Channel.WHATSAPP: (CATALOG_ID, "whatsapp_catalog_id"),
    Channel.TIKTOK: (TIKTOK_SHOP_ID, "tiktok_shop_id"),
}


class InvalidSocialAccount(DomainError):
    code = "INVALID_SOCIAL_ACCOUNT"


#: the other networks a shop can list its page for: where its posts are made by hand. Network -> the domains
#: its page links may use
PROFILE_NETWORKS: dict[str, tuple[str, ...]] = {
    "instagram": ("instagram.com",),
    "facebook_page": ("facebook.com", "fb.com"),
    "tiktok": ("tiktok.com",),
    "youtube": ("youtube.com", "youtu.be"),
    "x": ("x.com", "twitter.com"),
    "linkedin": ("linkedin.com",),
    "snapchat": ("snapchat.com",),
    "pinterest": ("pinterest.com",),
    "telegram": ("t.me", "telegram.me"),
}
HANDLE = re.compile(r"@?[A-Za-z0-9._-]{1,60}")


def clean_profiles(profiles: dict[str, str | None]) -> dict[str, str]:
    """Keeps the pages that are filled in: a known network and an @handle or a link on that network."""
    cleaned: dict[str, str] = {}
    for network, raw in profiles.items():
        value = (raw or "").strip()
        if network not in PROFILE_NETWORKS:
            raise InvalidSocialAccount(f"{network} is not a supported network", field=network)
        if not value:
            continue
        if not HANDLE.fullmatch(value):
            parsed = urlparse(value)
            host = (parsed.hostname or "").removeprefix("www.")
            ok = parsed.scheme == "https" and any(
                host == d or host.endswith("." + d) for d in PROFILE_NETWORKS[network]
            )
            if not ok or len(value) > 200:
                raise InvalidSocialAccount(
                    f"{network}: give an @handle or a https link on {PROFILE_NETWORKS[network][0]}",
                    field=network,
                )
        cleaned[network] = value
    return cleaned


def _external_id(value: str | None, pattern: re.Pattern[str], field: str) -> str | None:
    cleaned = (value or "").strip() or None
    if cleaned is not None and not pattern.fullmatch(cleaned):
        raise InvalidSocialAccount(f"{field} is not a valid id", field=field)
    return cleaned


@dataclass
class ProductRef:
    """Projection of a catalog product: what a post shows (name, description, brand, images, prices)."""

    product_id: UUID
    shop_id: UUID
    name: str
    description: str | None = None
    brand: str | None = None
    images: list[str] = field(default_factory=list)
    active: bool = True
    variants: dict[UUID, VariantInfo] = field(default_factory=dict)
    version: int = 0  # the catalog product's version this projection reflects

    def title(self, variant_id: UUID) -> str:
        v = self.variants.get(variant_id)
        attrs = (v.name or " ".join(v.attributes.values())) if v else ""
        return f"{self.name} {attrs}".strip()


@dataclass(frozen=True)
class VariantInfo:
    sku: str
    attributes: dict[str, str]
    prices: tuple[Money, ...]
    name: str | None = None  # the variant's name chosen by the shop ("Pack de 4"), shown before attributes

    def price(self, currency: Currency | None) -> Money | None:
        for p in self.prices:
            if currency is None or p.currency is currency:
                return p
        return None


@dataclass
class CampaignItem:
    variant_id: UUID
    product_id: UUID | None
    title: str
    quantity: int | None  # received quantity (supply campaign); None for a product's own post
    sku: str | None = None
    description: str | None = None
    brand: str | None = None
    price: Money | None = None
    image: str | None = None  # the main photo
    images: tuple[str, ...] = ()  # all photos, main first (at most 4)
    product_version: int = 0  # catalog version the details come from (clients wait for their edit)

    def problems(self) -> list[str]:
        """Why a social shop would refuse this product (it is then skipped, not the whole post)."""
        out = []
        if self.product_id is None:
            out.append("unknown_product")
        if self.price is None:
            out.append("no_price")
        if not self.image:
            out.append("no_image")
        return out


class CampaignStatus(StrEnum):
    DRAFT = "draft"  # prepared from the reception, waiting for the owner
    PUBLISHED = "published"  # published on at least one channel


@dataclass
class Publication:
    channel: Channel
    published_at: datetime
    published_by: UUID
    published: dict[str, str]  # variant id -> id on the social shop
    failed: dict[str, str]  # variant id -> reason
    sandbox: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "channel": self.channel.value,
            "published_at": self.published_at.isoformat(),
            "published_by": str(self.published_by),
            "published": self.published,
            "failed": self.failed,
            "sandbox": self.sandbox,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Publication:
        return cls(
            Channel(d["channel"]),
            datetime.fromisoformat(d["published_at"]),
            UUID(d["published_by"]),
            dict(d["published"]),
            dict(d["failed"]),
            bool(d.get("sandbox", False)),
        )


@dataclass
class Campaign(AggregateRoot):
    id: UUID
    shop_id: UUID
    supply_id: UUID | None  # exactly one of supply_id (the products of a reception)…
    created_at: datetime
    items: list[CampaignItem] = field(default_factory=list)
    publications: list[Publication] = field(default_factory=list)
    status: CampaignStatus = CampaignStatus.DRAFT
    version: int = 1
    product_id: UUID | None = None  # …and product_id (one product's own post, from its page)
    catalog: bool = False  # …or the whole catalogue (one per shop), from the products page

    @classmethod
    def for_catalog(cls, *, shop_id: UUID, now: datetime, items: list[CampaignItem]) -> Campaign:
        """One campaign per shop: every active product; publishing again updates the same posts."""
        campaign = cls(id=new_id(), shop_id=shop_id, supply_id=None, catalog=True, created_at=now)
        campaign.items = list(items)
        campaign.record(
            CampaignDrafted(
                shop_id=shop_id,
                aggregate_id=campaign.id,
                variants=[str(i.variant_id) for i in campaign.items],
            )
        )
        return campaign

    @classmethod
    def for_product(
        cls, *, shop_id: UUID, product_id: UUID, now: datetime, items: list[CampaignItem]
    ) -> Campaign:
        """One campaign per product: publishing again updates the same posts."""
        campaign = cls(id=new_id(), shop_id=shop_id, supply_id=None, product_id=product_id, created_at=now)
        campaign.items = list(items)
        campaign.record(
            CampaignDrafted(
                shop_id=shop_id,
                aggregate_id=campaign.id,
                product_id=product_id,
                variants=[str(i.variant_id) for i in campaign.items],
            )
        )
        return campaign

    @classmethod
    def draft(cls, *, shop_id: UUID, supply_id: UUID, now: datetime, items: list[CampaignItem]) -> Campaign:
        campaign = cls(id=new_id(), shop_id=shop_id, supply_id=supply_id, created_at=now)
        campaign.add_received(items)
        campaign.record(
            CampaignDrafted(
                shop_id=shop_id,
                aggregate_id=campaign.id,
                supply_id=supply_id,
                variants=[str(i.variant_id) for i in campaign.items],
            )
        )
        return campaign

    def add_received(self, items: list[CampaignItem]) -> None:
        """A partial reception, then the rest: one campaign per supply, quantities add up."""
        by_variant = {i.variant_id: i for i in self.items}
        for item in items:
            if not item.quantity or item.quantity <= 0:
                continue
            known = by_variant.get(item.variant_id)
            if known is not None:
                known.quantity = (known.quantity or 0) + item.quantity
            else:
                self.items.append(item)
                by_variant[item.variant_id] = item

    def refresh(self, current: Mapping[UUID, CampaignItem]) -> None:
        """Posts show the product as it is now (a photo or a price added after the reception): details
        come from `current`, the received quantity stays the campaign's own."""
        for n, item in enumerate(self.items):
            fresh = current.get(item.variant_id)
            if fresh is not None:
                self.items[n] = replace(fresh, quantity=item.quantity)

    def publishable(self) -> list[CampaignItem]:
        return [i for i in self.items if not i.problems()]

    def last_publication(self, channel: Channel) -> Publication | None:
        return next((p for p in reversed(self.publications) if p.channel is channel), None)

    def record_publication(self, publication: Publication) -> None:
        self.publications.append(publication)
        if publication.published:
            self.status = CampaignStatus.PUBLISHED
        self.record(
            CampaignPublished(
                shop_id=self.shop_id,
                aggregate_id=self.id,
                aggregate_version=self.version + 1,
                supply_id=self.supply_id,
                product_id=self.product_id,
                channel=publication.channel.value,
                published=sorted(publication.published),
                failed=sorted(publication.failed),
                sandbox=publication.sandbox,
            )
        )
