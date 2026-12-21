"""Marketing use cases: projections from other contexts, campaign drafts on reception, publishing."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from gnango_kernel.clock import Clock
from gnango_kernel.errors import AlreadyExists, DomainError, NotFound, PermissionDenied, VersionConflict
from gnango_kernel.money import Currency, Money
from gnango_kernel.permissions import Actor, Permission

from marketing.application.listing import payment_link
from marketing.application.ports import (
    ChannelUnavailable,
    MarketingUnitOfWork,
    Post,
    SecretBox,
    SocialPublisher,
    UowFactory,
)
from marketing.domain.model import (
    Campaign,
    CampaignItem,
    Channel,
    ChannelNotIncluded,
    ChannelNotLinked,
    InvalidSocialAccount,
    NothingToPublish,
    ProductRef,
    Publication,
    ShopProfile,
    VariantInfo,
)

CONSUMER = "marketing"
MAX_PAGE = 100


def _money(d: dict[str, Any]) -> Money:
    return Money(int(d["amount"]), Currency(d["currency"]))


# --- projections ------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class OnShopChanged:
    """account.shop.created/updated.v1 -> name and currency; account.subscription.changed.v1 -> features."""

    uow: UowFactory

    def __call__(self, envelope: dict[str, Any]) -> None:
        shop_id, data = UUID(envelope["shopid"]), envelope["data"]
        with self.uow(shop_id) as uow:
            if uow.inbox_seen(envelope["id"], CONSUMER):
                return
            shop = uow.shops.lock(shop_id)
            if envelope["type"] == "account.subscription.changed.v1":
                shop.features = frozenset(data.get("features", []))
            else:
                shop.name = data.get("name", shop.name)
                if data.get("currency"):
                    shop.currency = Currency(data["currency"])
            uow.shops.upsert(shop)
            uow.mark_inbox(envelope["id"], CONSUMER, envelope["type"])
            uow.commit()


@dataclass(frozen=True)
class OnProductChanged:
    """catalog.product.created/updated/archived.v1 -> what posts show."""

    uow: UowFactory

    def __call__(self, envelope: dict[str, Any]) -> None:
        shop_id, product_id, data = UUID(envelope["shopid"]), UUID(envelope["subject"]), envelope["data"]
        version = int(envelope.get("aggregateversion") or 0)
        with self.uow(shop_id) as uow:
            if uow.inbox_seen(envelope["id"], CONSUMER):
                return
            known = uow.products.get(product_id, lock=True)
            if known and version and known.version > version:
                pass  # arrived late: a newer state is already projected
            elif envelope["type"] == "catalog.product.archived.v1":
                if known:
                    known.active, known.version = False, max(version, known.version)
                    uow.products.upsert(known)
            else:
                uow.products.upsert(
                    ProductRef(
                        product_id=product_id,
                        shop_id=shop_id,
                        name=data["name"],
                        description=data.get("description"),
                        brand=data.get("brand"),
                        images=list(data.get("images") or []),
                        active=bool(data.get("active", True)),
                        variants={
                            UUID(v["variant_id"]): VariantInfo(
                                sku=v.get("sku", ""),
                                attributes=dict(v.get("attributes") or {}),
                                prices=tuple(_money(p) for p in v.get("prices") or []),
                                name=(v.get("title") or "").strip() or None,
                            )
                            for v in data.get("variants", [])
                            if v.get("active", True)  # a deactivated variant is not offered
                        },
                        version=version,
                    )
                )
            uow.mark_inbox(envelope["id"], CONSUMER, envelope["type"])
            uow.commit()


def _item(
    uow: MarketingUnitOfWork, shop: ShopProfile | None, variant_id: UUID, label: str, quantity: int | None
) -> CampaignItem:
    """What a post shows for a variant, from the current catalog projection."""
    product = uow.products.by_variant(variant_id)
    variant = product.variants.get(variant_id) if product else None
    return CampaignItem(
        variant_id=variant_id,
        product_id=product.product_id if product else None,
        title=product.title(variant_id) if product else label,
        quantity=quantity,
        sku=variant.sku if variant else None,
        description=product.description if product else None,
        brand=product.brand if product else None,
        price=variant.price(shop.currency if shop else None) if variant else None,
        image=product.images[0] if product and product.images else None,
        images=tuple(product.images[:4]) if product else (),
        product_version=product.version if product else 0,
    )


def _product_items(
    uow: MarketingUnitOfWork, shop: ShopProfile | None, product: ProductRef
) -> list[CampaignItem]:
    """A product's own post: one catalog item per active variant, no quantity."""
    return [_item(uow, shop, variant_id, product.name, None) for variant_id in product.variants]


CATALOG_MAX = 1000  # products in a whole-catalogue post


def _catalog_items(uow: MarketingUnitOfWork, shop: ShopProfile | None) -> list[CampaignItem]:
    """Every active product's variants, no quantity (stock stays Meta's/TikTok's business)."""
    return [item for p in uow.products.active(CATALOG_MAX) for item in _product_items(uow, shop, p)]


def _refreshed(uow: MarketingUnitOfWork, campaign: Campaign) -> Campaign:
    shop = uow.shops.get(campaign.shop_id)
    if campaign.catalog:  # follows the catalogue: products added, removed or changed since
        campaign.items = _catalog_items(uow, shop)
        return campaign
    if campaign.product_id:  # follows the product: variants added or deactivated since
        product = uow.products.get(campaign.product_id)
        if product:
            campaign.items = _product_items(uow, shop, product)
        return campaign
    current = {}
    for item in campaign.items:
        if uow.products.by_variant(item.variant_id):  # an unknown product keeps its reception label
            current[item.variant_id] = _item(uow, shop, item.variant_id, item.title, item.quantity)
    campaign.refresh(current)
    return campaign


@dataclass(frozen=True)
class OnSupplyReceived:
    """inventory.supply.received.v1 -> a draft campaign of the received products (one per supply)."""

    uow: UowFactory
    clock: Clock

    def __call__(self, envelope: dict[str, Any]) -> None:
        shop_id, supply_id = UUID(envelope["shopid"]), UUID(envelope["subject"])
        with self.uow(shop_id) as uow:
            if uow.inbox_seen(envelope["id"], CONSUMER):
                return
            shop = uow.shops.get(shop_id)
            items = []
            for line in envelope["data"].get("lines", []):
                items.append(
                    _item(uow, shop, UUID(line["variant_id"]), line.get("label", ""), int(line["quantity"]))
                )
            campaign = uow.campaigns.for_supply(supply_id)
            if campaign:
                campaign.add_received(items)
                uow.campaigns.save(campaign)
            elif any((i.quantity or 0) > 0 for i in items):
                uow.campaigns.add(
                    Campaign.draft(shop_id=shop_id, supply_id=supply_id, now=self.clock.now(), items=items)
                )
            uow.mark_inbox(envelope["id"], CONSUMER, envelope["type"])
            uow.commit()


# --- queries ----------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class ChannelState:
    channel: Channel
    included: bool  # in the shop's plan
    linked: bool  # an admin entered the shop's account id
    available: bool  # the platform can publish there (credentials / adapter)
    sandbox: bool


def channel_states(
    shop: ShopProfile | None, publishers: Mapping[Channel, SocialPublisher | None]
) -> list[ChannelState]:
    out = []
    for channel in Channel:
        publisher = publishers.get(channel)
        out.append(
            ChannelState(
                channel=channel,
                included=bool(shop and shop.includes(channel)),
                linked=bool(shop and shop.target(channel)),
                available=publisher is not None
                and (
                    not getattr(publisher, "needs_shop_token", False)
                    or bool(shop and shop.has_token_for(channel))
                ),
                sandbox=bool(publisher and publisher.sandbox),
            )
        )
    return out


@dataclass(frozen=True)
class GetChannels:
    uow: UowFactory
    publishers: Mapping[Channel, SocialPublisher | None]

    def __call__(self, actor: Actor) -> list[ChannelState]:
        actor.require(Permission.CATALOG_READ)
        with self.uow(actor.shop_id) as uow:
            return channel_states(uow.shops.get(actor.shop_id), self.publishers)


@dataclass(frozen=True)
class ListCampaigns:
    uow: UowFactory

    def __call__(
        self,
        actor: Actor,
        *,
        supply_id: UUID | None = None,
        product_id: UUID | None = None,
        catalog: bool = False,
        after: UUID | None = None,
        limit: int = 50,
    ) -> list[Campaign]:
        actor.require(Permission.CATALOG_READ)
        with self.uow(actor.shop_id) as uow:
            if catalog:
                whole = uow.campaigns.for_catalog()
                return [_refreshed(uow, whole)] if whole else []
            if product_id:
                own = uow.campaigns.for_product(product_id)
                return [_refreshed(uow, own)] if own else []
            if supply_id:
                found = uow.campaigns.for_supply(supply_id)
                return [_refreshed(uow, found)] if found else []
            page = uow.campaigns.search(after=after, limit=max(1, min(limit, MAX_PAGE)))
            return [_refreshed(uow, c) for c in page]


@dataclass(frozen=True)
class GetCampaign:
    uow: UowFactory

    def __call__(self, actor: Actor, campaign_id: UUID) -> Campaign:
        actor.require(Permission.CATALOG_READ)
        with self.uow(actor.shop_id) as uow:
            campaign = uow.campaigns.get(campaign_id)
            if not campaign:
                raise NotFound("campaign not found")
            return _refreshed(uow, campaign)


# --- publishing -------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class PublishCampaign:
    """The owner's "Publier": each chosen channel gets the publishable products, each with its payment link.
    Products a social shop would refuse (no price, no image) are reported, not sent."""

    uow: UowFactory
    clock: Clock
    publishers: Mapping[Channel, SocialPublisher | None]
    storefront_url: str

    def __call__(
        self, actor: Actor, campaign_id: UUID, *, channels: list[Channel], expected_version: int
    ) -> Campaign:
        actor.require(Permission.CAMPAIGNS_PUBLISH)
        if not channels:
            raise DomainError("choose at least one channel", code="NO_CHANNEL")
        with self.uow(actor.shop_id) as uow:
            campaign = uow.campaigns.get(campaign_id)
            if not campaign:
                raise NotFound("campaign not found")
            if campaign.version != expected_version:
                raise VersionConflict("the campaign changed meanwhile")
            shop = uow.shops.get(actor.shop_id) or ShopProfile(actor.shop_id)
            _refreshed(uow, campaign)  # saved below: the campaign keeps what was actually posted
            items = campaign.publishable()
            if not items:
                raise NothingToPublish("no product of this supply has both a price and a photo")
            for channel in dict.fromkeys(channels):
                if not shop.includes(channel):
                    raise ChannelNotIncluded(f"{channel.value} is not included in the shop's plan")
                target = shop.target(channel)
                if not target:
                    raise ChannelNotLinked(f"no {channel.value} account is linked to this shop yet")
                publisher = self.publishers.get(channel)
                if publisher is None:
                    raise ChannelUnavailableError(f"publishing on {channel.value} is not available yet")
                before = campaign.last_publication(channel)
                known = before.published if before else {}
                posts = [
                    Post(i, self.link(actor.shop_id, i, campaign), known.get(str(i.variant_id)))
                    for i in items
                ]
                try:
                    result = publisher.publish(channel, target, shop, posts)
                except ChannelUnavailable as e:
                    raise ChannelUnavailableError(str(e)) from e
                campaign.record_publication(
                    Publication(
                        channel=channel,
                        published_at=self.clock.now(),
                        published_by=actor.user_id,
                        published=result.published,
                        failed=result.failed,
                        sandbox=publisher.sandbox,
                    )
                )
            uow.campaigns.save(campaign)
            uow.commit()
            return campaign

    def link(self, shop_id: UUID, item: CampaignItem, campaign: Campaign) -> str:
        """Payment page of the product, the variant preselected; `c` attributes orders to the campaign."""
        return payment_link(self.storefront_url, campaign, item)


class ChannelUnavailableError(DomainError):
    code = "CHANNEL_UNAVAILABLE"


# --- platform admin: which social accounts a shop publishes to ----------------------------------------------
@dataclass(frozen=True)
class Operator:
    user_id: UUID
    is_admin: bool

    def require_admin(self) -> None:
        if not self.is_admin:
            raise PermissionDenied("platform administrators only")


@dataclass(frozen=True)
class GetShopChannels:
    uow: UowFactory

    def __call__(self, operator: Operator, shop_id: UUID) -> ShopProfile:
        operator.require_admin()
        with self.uow(shop_id) as uow:
            return uow.shops.get(shop_id) or ShopProfile(shop_id)


def ensure_unclaimed(uow_factory: UowFactory, shop_id: UUID, external_ids: set[str]) -> None:
    """A catalogue or TikTok shop belongs to one Gnango shop only (the platform's credentials publish
    into it)."""
    if not external_ids:
        return
    with uow_factory(system=True) as everyone:
        taken = everyone.shops.holders_of(external_ids) - {shop_id}
    if taken:
        raise AlreadyExists(
            "this catalogue or TikTok shop is already linked to another Gnango shop",
            code="SOCIAL_ACCOUNT_TAKEN",
        )


def _apply_meta_token(shop: ShopProfile, token: str | None, secrets: SecretBox | None) -> None:
    """None leaves the stored token alone; an empty value removes it; anything else replaces it (sealed)."""
    if token is None:
        return
    cleaned = token.strip()
    if not cleaned:
        shop.set_meta_token(None, None)
        return
    if secrets is None or not re.fullmatch(r"[A-Za-z0-9_\-|.]{20,600}", cleaned):
        raise InvalidSocialAccount(
            "meta_access_token does not look like a Meta access token", field="meta_access_token"
        )
    shop.set_meta_token(secrets.seal(cleaned), "…" + cleaned[-4:])


def _link_channels(
    uow_factory: UowFactory,
    shop_id: UUID,
    *,
    facebook_catalog_id: str | None,
    whatsapp_catalog_id: str | None,
    tiktok_shop_id: str | None,
    whatsapp_channel_id: str | None = None,
    social_profiles: dict[str, str | None] | None = None,
    meta_access_token: str | None = None,
    secrets: SecretBox | None = None,
    expected_version: int | None = None,
) -> ShopProfile:
    """Gnango's platform credentials publish into whatever catalogue is linked, so a catalogue or TikTok shop
    belongs to one Gnango shop only: otherwise one owner could publish into another shop's catalogue."""
    ids: dict[str, Any] = {
        "facebook_catalog_id": facebook_catalog_id,
        "whatsapp_catalog_id": whatsapp_catalog_id,
        "tiktok_shop_id": tiktok_shop_id,
        "whatsapp_channel_id": whatsapp_channel_id,
        "social_profiles": social_profiles,
    }
    probe = ShopProfile(shop_id)
    probe.link(**ids)  # validates and cleans them
    ensure_unclaimed(uow_factory, shop_id, probe.linked_ids())
    # a race between two shops claiming the same id at once ends on the unique indexes (migration 0004)
    with uow_factory(shop_id) as uow:
        shop = uow.shops.lock(shop_id)
        if expected_version is not None and shop.version != expected_version:
            raise VersionConflict("the social accounts changed meanwhile")
        shop.link(**ids)
        _apply_meta_token(shop, meta_access_token, secrets)
        shop.version += 1
        uow.shops.upsert(shop)
        uow.commit()
        return shop


@dataclass(frozen=True)
class LinkShopChannels:
    """Platform admin, from the admin console (support)."""

    uow: UowFactory
    secrets: SecretBox | None = None

    def __call__(
        self,
        operator: Operator,
        shop_id: UUID,
        *,
        facebook_catalog_id: str | None,
        whatsapp_catalog_id: str | None,
        tiktok_shop_id: str | None,
        whatsapp_channel_id: str | None = None,
        social_profiles: dict[str, str | None] | None = None,
        meta_access_token: str | None = None,
    ) -> ShopProfile:
        operator.require_admin()
        return _link_channels(
            self.uow,
            shop_id,
            facebook_catalog_id=facebook_catalog_id,
            whatsapp_catalog_id=whatsapp_catalog_id,
            tiktok_shop_id=tiktok_shop_id,
            whatsapp_channel_id=whatsapp_channel_id,
            social_profiles=social_profiles,
            meta_access_token=meta_access_token,
            secrets=self.secrets,
        )


@dataclass(frozen=True)
class GetOwnChannels:
    uow: UowFactory

    def __call__(self, actor: Actor) -> ShopProfile:
        actor.require(Permission.CHANNELS_MANAGE)
        with self.uow(actor.shop_id) as uow:
            return uow.shops.get(actor.shop_id) or ShopProfile(actor.shop_id)


@dataclass(frozen=True)
class PrepareCampaign:
    """Owner: a campaign for a supply received before marketing listened (or whose event was missed).
    Idempotent: the supply's existing campaign is returned unchanged."""

    uow: UowFactory
    clock: Clock

    def __call__(self, actor: Actor, supply_id: UUID, lines: list[tuple[UUID, str, int]]) -> Campaign:
        actor.require(Permission.CAMPAIGNS_PUBLISH)
        with self.uow(actor.shop_id) as uow:
            existing = uow.campaigns.for_supply(supply_id)
            if existing:
                return _refreshed(uow, existing)
        OnSupplyReceived(self.uow, self.clock)(
            {
                "id": f"prepare:{supply_id}",
                "type": "inventory.supply.received.v1",
                "shopid": str(actor.shop_id),
                "subject": str(supply_id),
                "data": {
                    "lines": [{"variant_id": str(v), "label": label, "quantity": q} for v, label, q in lines]
                },
            }
        )
        with self.uow(actor.shop_id) as uow:
            created = uow.campaigns.for_supply(supply_id)
            if not created:
                raise NothingToPublish("nothing was received in this supply")
            return _refreshed(uow, created)


@dataclass(frozen=True)
class PrepareCatalogCampaign:
    """Owner, from the products page: the whole catalogue as one post on the social channels. One campaign
    per shop (idempotent): publishing again updates the same catalog items, new products included."""

    uow: UowFactory
    clock: Clock

    def __call__(self, actor: Actor) -> Campaign:
        actor.require(Permission.CAMPAIGNS_PUBLISH)
        with self.uow(actor.shop_id) as uow:
            existing = uow.campaigns.for_catalog()
            if existing:
                return _refreshed(uow, existing)
            shop = uow.shops.get(actor.shop_id)
            items = _catalog_items(uow, shop)
            if not items:
                raise NothingToPublish("the catalogue has no active product yet")
            campaign = Campaign.for_catalog(shop_id=actor.shop_id, now=self.clock.now(), items=items)
            uow.campaigns.add(campaign)
            uow.commit()
            return campaign


@dataclass(frozen=True)
class PrepareProductCampaign:
    """Owner, from a product's page: its own post on the social channels, whatever supply it came from.
    One campaign per product (idempotent): publishing again updates the same catalog items."""

    uow: UowFactory
    clock: Clock

    def __call__(self, actor: Actor, product_id: UUID) -> Campaign:
        actor.require(Permission.CAMPAIGNS_PUBLISH)
        with self.uow(actor.shop_id) as uow:
            existing = uow.campaigns.for_product(product_id)
            if existing:
                return _refreshed(uow, existing)
            product = uow.products.get(product_id)
            if product is None or not product.active:
                raise NotFound("product not found")
            if not product.variants:
                raise NothingToPublish("this product has no active variant")
            shop = uow.shops.get(actor.shop_id)
            campaign = Campaign.for_product(
                shop_id=actor.shop_id,
                product_id=product_id,
                now=self.clock.now(),
                items=_product_items(uow, shop, product),
            )
            uow.campaigns.add(campaign)
            uow.commit()
            return campaign
