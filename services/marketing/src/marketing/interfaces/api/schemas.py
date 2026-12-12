from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from gnango_web.schemas import MoneyModel
from pydantic import BaseModel, Field, model_validator

from marketing.application.listing import listing_of, payment_link
from marketing.application.use_cases import ChannelState
from marketing.domain.model import Campaign, CampaignItem, CampaignStatus, Channel, Publication, ShopProfile


class ListingOut(BaseModel):
    """What the social shops receive for this item: the owner's preview shows exactly this."""

    title: str
    description: str
    brand: str | None
    price: MoneyModel | None
    images: list[str] = Field(description="Main photo first")
    link: str = Field(description="The Gnango payment page")

    @classmethod
    def of(cls, item: CampaignItem, link: str) -> ListingOut:
        x = listing_of(item, link)
        return cls(
            title=x.title,
            description=x.description,
            brand=x.brand,
            price=MoneyModel.of(x.price) if x.price else None,
            images=list(x.images),
            link=x.link,
        )


class CampaignItemOut(BaseModel):
    variant_id: UUID
    product_id: UUID | None
    title: str
    quantity: int | None = Field(description="Received quantity; null on a product's own post")
    price: MoneyModel | None
    image: str | None
    product_version: int = Field(
        description="Catalog version shown; behind the product's means an update is on its way"
    )
    problems: list[str] = Field(
        description="Why social shops would refuse it: no_price, no_image, unknown_product"
    )

    @classmethod
    def of(cls, i: CampaignItem) -> CampaignItemOut:
        return cls(
            variant_id=i.variant_id,
            product_id=i.product_id,
            title=i.title,
            quantity=i.quantity,
            price=MoneyModel.of(i.price) if i.price else None,
            image=i.image,
            product_version=i.product_version,
            problems=i.problems(),
        )


class PublicationOut(BaseModel):
    channel: Channel
    published_at: datetime
    published: int
    failed: dict[str, str] = Field(description="Variant id -> reason")
    sandbox: bool

    @classmethod
    def of(cls, p: Publication) -> PublicationOut:
        return cls(
            channel=p.channel,
            published_at=p.published_at,
            published=len(p.published),
            failed=p.failed,
            sandbox=p.sandbox,
        )


class CampaignOut(BaseModel):
    id: UUID
    supply_id: UUID | None
    product_id: UUID | None
    created_at: datetime
    status: CampaignStatus
    items: list[CampaignItemOut]
    publications: list[PublicationOut]
    links: dict[str, str] = Field(description="Variant id -> its payment page, as posted")
    listings: dict[str, ListingOut] = Field(
        description="Variant id -> its listing, as the social shops get it"
    )
    version: int

    @classmethod
    def of(cls, c: Campaign, storefront_url: str) -> CampaignOut:
        links = {str(i.variant_id): payment_link(storefront_url, c, i) for i in c.items if i.product_id}
        return cls(
            id=c.id,
            supply_id=c.supply_id,
            product_id=c.product_id,
            created_at=c.created_at,
            status=c.status,
            items=[CampaignItemOut.of(i) for i in c.items],
            publications=[PublicationOut.of(p) for p in c.publications],
            links=links,
            listings={
                str(i.variant_id): ListingOut.of(i, links[str(i.variant_id)]) for i in c.items if i.product_id
            },
            version=c.version,
        )


class PublishIn(BaseModel):
    channels: list[Channel] = Field(min_length=1)


class PrepareLineIn(BaseModel):
    variant_id: UUID
    label: str = Field(default="", max_length=250)
    quantity: int = Field(ge=0)


class PrepareIn(BaseModel):
    """Either a supply and its received lines, or a product (its own post)."""

    supply_id: UUID | None = None
    lines: list[PrepareLineIn] = Field(default_factory=list, max_length=500)
    product_id: UUID | None = None

    @model_validator(mode="after")
    def _one_source(self) -> PrepareIn:
        if (self.supply_id is None) == (self.product_id is None):
            raise ValueError("give supply_id (with lines) or product_id")
        if self.supply_id is not None and not self.lines:
            raise ValueError("a supply campaign needs its received lines")
        return self


class ChannelOut(BaseModel):
    channel: Channel
    included: bool = Field(description="In the shop's plan")
    linked: bool = Field(description="A Gnango admin linked the shop's account")
    available: bool = Field(description="Gnango can publish there today")
    sandbox: bool = Field(description="Dev: nothing is really published")

    @classmethod
    def of(cls, s: ChannelState) -> ChannelOut:
        return cls(
            channel=s.channel, included=s.included, linked=s.linked, available=s.available, sandbox=s.sandbox
        )


class ShopChannelsIn(BaseModel):
    facebook_catalog_id: str | None = Field(
        default=None, max_length=64, description="Meta commerce catalogue id"
    )
    whatsapp_catalog_id: str | None = Field(
        default=None, max_length=64, description="Catalogue linked to the WhatsApp Business account"
    )
    tiktok_shop_id: str | None = Field(default=None, max_length=64)


class WhatsAppGroupIn(BaseModel):
    link: str | None = Field(
        default=None, max_length=300, description="https://chat.whatsapp.com/... ; empty to clear"
    )


class ShopChannelsOut(ShopChannelsIn):
    shop_id: UUID
    channels: list[ChannelOut]
    verified_channels: list[Channel] = Field(
        description="Channels whose account the owner proved by signing in to the network (the others were "
        "linked by a Gnango admin)"
    )
    whatsapp_group_link: str | None = Field(
        default=None, description="Invite link of the WhatsApp group the owner tests posts in"
    )
    version: int
    sharing: str | None = Field(
        default=None,
        description="Only right after a sign-in link: `done` (the catalogue was shared with Gnango's "
        "business), `manual` (the owner must share it) or `not_needed`",
    )

    @classmethod
    def of(cls, shop: ShopProfile, states: list[ChannelState]) -> ShopChannelsOut:
        return cls(
            shop_id=shop.shop_id,
            facebook_catalog_id=shop.facebook_catalog_id,
            whatsapp_catalog_id=shop.whatsapp_catalog_id,
            tiktok_shop_id=shop.tiktok_shop_id,
            channels=[ChannelOut.of(s) for s in states],
            verified_channels=sorted(Channel(c) for c in shop.login_verified),
            whatsapp_group_link=shop.whatsapp_group_link,
            version=shop.version,
        )


class SocialProvider(StrEnum):
    META = "meta"  # Facebook Login: Facebook Shop + WhatsApp Business catalogues
    TIKTOK = "tiktok"  # TikTok Shop seller authorisation


class ConnectIn(BaseModel):
    provider: SocialProvider


class ConnectOut(BaseModel):
    authorize_url: str = Field(
        description="Send the owner's browser here; the network returns them to the web app"
    )


class ConnectCallbackIn(BaseModel):
    code: str = Field(min_length=1, max_length=2000)
    state: str = Field(min_length=1, max_length=2000)


class SocialOptionOut(BaseModel):
    id: str
    name: str
    detail: str
    channels: list[Channel] = Field(description="The shop's channels this account can feed")


class LoginAccountsOut(BaseModel):
    provider: SocialProvider
    ticket: str = Field(
        description="Signed list of these accounts, valid 10 minutes; sent back with the choice"
    )
    options: list[SocialOptionOut]


class LinkFromLoginIn(BaseModel):
    ticket: str = Field(min_length=1, max_length=4000)
    account_id: str = Field(min_length=1, max_length=64)
    channels: list[Channel] = Field(min_length=1)
