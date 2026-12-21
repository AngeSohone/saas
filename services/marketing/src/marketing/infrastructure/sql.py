from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import Any
from uuid import UUID

from gnango_db.uow import SqlUnitOfWork, TrackingRepository
from gnango_kernel.errors import AlreadyExists, VersionConflict
from gnango_kernel.money import Currency
from sqlalchemy import Engine, or_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, delete, select

from marketing.domain.model import Campaign, CampaignStatus, ProductRef, Publication, ShopProfile
from marketing.domain.social_posts import NetworkResult, PostStatus, SocialPost
from marketing.infrastructure.serialization import item_dict, item_of, variants_dict, variants_of
from marketing.infrastructure.tables import (
    CampaignRow,
    ProductRefRow,
    ShopProfileRow,
    SocialPostRow,
    VariantRefRow,
)


def _campaign(r: CampaignRow) -> Campaign:
    return Campaign(
        id=r.id,
        shop_id=r.shop_id,
        supply_id=r.supply_id,
        product_id=r.product_id,
        catalog=r.catalog,
        created_at=r.created_at,
        items=[item_of(i) for i in r.items],
        publications=[Publication.from_dict(p) for p in r.publications],
        status=CampaignStatus(r.status),
        version=r.version,
    )


class SqlCampaigns(TrackingRepository):
    def __init__(self, s: Session) -> None:
        super().__init__()
        self._s = s

    def get(self, campaign_id: UUID) -> Campaign | None:
        row = self._s.get(CampaignRow, campaign_id)
        return self._track(_campaign(row)) if row else None

    def for_supply(self, supply_id: UUID) -> Campaign | None:
        row = self._s.exec(select(CampaignRow).where(CampaignRow.supply_id == supply_id)).first()
        return self._track(_campaign(row)) if row else None

    def for_product(self, product_id: UUID) -> Campaign | None:
        row = self._s.exec(select(CampaignRow).where(CampaignRow.product_id == product_id)).first()
        return self._track(_campaign(row)) if row else None

    def for_catalog(self) -> Campaign | None:
        row = self._s.exec(select(CampaignRow).where(col(CampaignRow.catalog).is_(True))).first()
        return self._track(_campaign(row)) if row else None

    def add(self, campaign: Campaign) -> None:
        row = CampaignRow(
            id=campaign.id,
            shop_id=campaign.shop_id,
            supply_id=campaign.supply_id,
            product_id=campaign.product_id,
            catalog=campaign.catalog,
            created_at=campaign.created_at,
            status=campaign.status.value,
        )
        self._write(row, campaign)
        self._track(campaign)

    def save(self, campaign: Campaign) -> None:
        row = self._s.get(CampaignRow, campaign.id, with_for_update=True, populate_existing=True)
        if row is None or row.version != campaign.version:
            raise VersionConflict("the campaign was modified by someone else")
        campaign.version += 1
        self._write(row, campaign)
        self._track(campaign)

    def _write(self, row: CampaignRow, c: Campaign) -> None:
        row.status = c.status.value
        row.items = [item_dict(i) for i in c.items]
        row.publications = [p.as_dict() for p in c.publications]
        row.version = c.version
        self._s.add(row)

    def search(self, *, after: UUID | None, limit: int) -> list[Campaign]:
        stmt = select(CampaignRow)
        if after:
            stmt = stmt.where(CampaignRow.id < after)
        rows = self._s.exec(stmt.order_by(col(CampaignRow.id).desc()).limit(limit)).all()
        return [_campaign(r) for r in rows]


class SqlProducts:
    def __init__(self, s: Session) -> None:
        self._s = s

    @staticmethod
    def _of(r: ProductRefRow) -> ProductRef:
        return ProductRef(
            product_id=r.product_id,
            shop_id=r.shop_id,
            name=r.name,
            description=r.description,
            brand=r.brand,
            images=list(r.images),
            active=r.active,
            variants=variants_of(r.variants),
            version=r.version,
        )

    def get(self, product_id: UUID, *, lock: bool = False) -> ProductRef | None:
        row = self._s.get(ProductRefRow, product_id, with_for_update=lock, populate_existing=lock)
        return self._of(row) if row else None

    def active(self, limit: int) -> list[ProductRef]:
        stmt = select(ProductRefRow).where(col(ProductRefRow.active).is_(True))
        return [self._of(r) for r in self._s.exec(stmt.order_by(col(ProductRefRow.name)).limit(limit)).all()]

    def by_variant(self, variant_id: UUID) -> ProductRef | None:
        ref = self._s.get(VariantRefRow, variant_id)
        return self.get(ref.product_id) if ref else None

    def upsert(self, p: ProductRef) -> None:
        row = self._s.get(ProductRefRow, p.product_id) or ProductRefRow(
            product_id=p.product_id, shop_id=p.shop_id, name=p.name
        )
        row.name, row.description, row.brand = p.name[:200], p.description, p.brand
        row.images, row.active, row.variants = list(p.images), p.active, variants_dict(p.variants)
        row.version = p.version
        self._s.add(row)
        self._s.exec(delete(VariantRefRow).where(col(VariantRefRow.product_id) == p.product_id))  # type: ignore[call-overload]
        for variant_id in p.variants:
            self._s.merge(VariantRefRow(variant_id=variant_id, shop_id=p.shop_id, product_id=p.product_id))


class SqlShops:
    def __init__(self, s: Session) -> None:
        self._s = s

    def lock(self, shop_id: UUID) -> ShopProfile:
        row = ShopProfileRow(shop_id=shop_id)
        self._s.execute(
            insert(ShopProfileRow)
            .values(
                shop_id=shop_id,
                name="",
                features=[],
                version=1,
                dt_created=row.dt_created,
                dt_updated=row.dt_updated,
            )
            .on_conflict_do_nothing(index_elements=["shop_id"])
        )
        shop = self.get(shop_id, lock=True)
        assert shop is not None
        return shop

    def get(self, shop_id: UUID, lock: bool = False) -> ShopProfile | None:
        r = self._s.get(ShopProfileRow, shop_id, with_for_update=lock, populate_existing=lock)
        if not r:
            return None
        return ShopProfile(
            shop_id=r.shop_id,
            name=r.name,
            currency=Currency(r.currency) if r.currency else None,
            features=frozenset(r.features),
            facebook_catalog_id=r.facebook_catalog_id,
            whatsapp_catalog_id=r.whatsapp_catalog_id,
            tiktok_shop_id=r.tiktok_shop_id,
            login_verified=frozenset(r.login_verified or ()),
            whatsapp_group_link=r.whatsapp_group_link,
            whatsapp_channel_id=r.whatsapp_channel_id,
            social_profiles=dict(r.social_profiles or {}),
            meta_token_sealed=r.meta_token_sealed,
            meta_token_hint=r.meta_token_hint,
            meta_token_expires_at=r.meta_token_expires_at,
            tiktok_token_sealed=r.tiktok_token_sealed,
            tiktok_token_expires_at=r.tiktok_token_expires_at,
            page_id=r.page_id,
            page_name=r.page_name,
            instagram_id=r.instagram_id,
            instagram_name=r.instagram_name,
            page_token_sealed=r.page_token_sealed,
            version=r.version,
        )

    def upsert(self, shop: ShopProfile) -> None:
        row = self._s.get(ShopProfileRow, shop.shop_id) or ShopProfileRow(shop_id=shop.shop_id)
        row.name, row.currency = shop.name, shop.currency.value if shop.currency else None
        row.features = sorted(shop.features)
        row.facebook_catalog_id, row.whatsapp_catalog_id, row.tiktok_shop_id = (
            shop.facebook_catalog_id,
            shop.whatsapp_catalog_id,
            shop.tiktok_shop_id,
        )
        row.login_verified = sorted(shop.login_verified)
        row.whatsapp_group_link = shop.whatsapp_group_link
        row.whatsapp_channel_id = shop.whatsapp_channel_id
        row.social_profiles = dict(shop.social_profiles)
        row.meta_token_sealed = shop.meta_token_sealed
        row.meta_token_hint = shop.meta_token_hint
        row.meta_token_expires_at = shop.meta_token_expires_at
        row.tiktok_token_sealed = shop.tiktok_token_sealed
        row.tiktok_token_expires_at = shop.tiktok_token_expires_at
        row.page_id, row.page_name = shop.page_id, shop.page_name
        row.instagram_id, row.instagram_name = shop.instagram_id, shop.instagram_name
        row.page_token_sealed = shop.page_token_sealed
        row.version = shop.version
        self._s.add(row)
        try:
            self._s.flush()
        except IntegrityError as e:  # two shops claimed the same catalogue at the same moment
            raise AlreadyExists(
                "this catalogue or TikTok shop is already linked to another Gnango shop",
                code="SOCIAL_ACCOUNT_TAKEN",
            ) from e

    def expiring_tokens(self, before: datetime) -> list[UUID]:
        rows = self._s.execute(
            select(ShopProfileRow.shop_id).where(
                col(ShopProfileRow.meta_token_expires_at).is_not(None),
                col(ShopProfileRow.meta_token_expires_at) < before,
            )
        )
        return [r[0] for r in rows]

    def expiring_tiktok_tokens(self, before: datetime) -> list[UUID]:
        rows = self._s.execute(
            select(ShopProfileRow.shop_id).where(
                col(ShopProfileRow.tiktok_token_expires_at).is_not(None),
                col(ShopProfileRow.tiktok_token_expires_at) < before,
            )
        )
        return [r[0] for r in rows]

    def holders_of(self, external_ids: set[str]) -> set[UUID]:
        ids = list(external_ids)
        rows = self._s.execute(
            select(ShopProfileRow.shop_id).where(
                or_(
                    col(ShopProfileRow.facebook_catalog_id).in_(ids),
                    col(ShopProfileRow.whatsapp_catalog_id).in_(ids),
                    col(ShopProfileRow.tiktok_shop_id).in_(ids),
                )
            )
        )
        return {r[0] for r in rows}


def _post(r: SocialPostRow) -> SocialPost:
    return SocialPost(
        id=r.id, shop_id=r.shop_id, text=r.text, images=tuple(r.images), networks=tuple(r.networks),
        created_at=r.created_at, created_by=r.created_by, link=r.link, product_id=r.product_id,
        status=PostStatus(r.status), scheduled_at=r.scheduled_at, published_at=r.published_at,
        results=[NetworkResult(**x) for x in r.results], version=r.version,
    )  # fmt: skip


class SqlSocialPosts(TrackingRepository):
    def __init__(self, s: Session) -> None:
        super().__init__()
        self._s = s

    def get(self, post_id: UUID) -> SocialPost | None:
        row = self._s.get(SocialPostRow, post_id)
        return self._track(_post(row)) if row else None

    def _write(self, row: SocialPostRow, p: SocialPost) -> None:
        row.text, row.images, row.link, row.product_id = p.text, list(p.images), p.link, p.product_id
        row.networks, row.status = list(p.networks), p.status.value
        row.scheduled_at, row.published_at, row.created_by = p.scheduled_at, p.published_at, p.created_by
        row.results = [asdict(r) for r in p.results]
        row.version = p.version
        self._s.add(row)

    def add(self, post: SocialPost) -> None:
        self._write(
            SocialPostRow(
                id=post.id, shop_id=post.shop_id, created_at=post.created_at, status=post.status.value
            ),
            post,
        )
        self._track(post)

    def save(self, post: SocialPost) -> None:
        row = self._s.get(SocialPostRow, post.id, with_for_update=True, populate_existing=True)
        if row is None or row.version != post.version:
            raise VersionConflict("the post was modified by someone else")
        post.version += 1
        self._write(row, post)
        self._track(post)

    def delete(self, post_id: UUID) -> None:
        row = self._s.get(SocialPostRow, post_id)
        if row:
            self._s.delete(row)

    def search(self, *, limit: int) -> list[SocialPost]:
        stmt = select(SocialPostRow).order_by(col(SocialPostRow.created_at).desc()).limit(limit)
        return [_post(r) for r in self._s.exec(stmt).all()]

    def due(self, now: datetime, limit: int) -> list[SocialPost]:
        stmt = (
            select(SocialPostRow)
            .where(
                col(SocialPostRow.status) == PostStatus.SCHEDULED.value,
                col(SocialPostRow.scheduled_at) <= now,
            )
            .order_by(col(SocialPostRow.scheduled_at))
            .limit(limit)
        )
        return [_post(r) for r in self._s.exec(stmt).all()]


class SqlMarketingUow(SqlUnitOfWork):
    def _repositories(self, session: Session) -> list[TrackingRepository]:
        self.campaigns = SqlCampaigns(session)
        self.products, self.shops = SqlProducts(session), SqlShops(session)
        self.social_posts = SqlSocialPosts(session)
        return [self.campaigns, self.social_posts]


def sql_uow_factory(engine: Engine) -> Any:
    def factory(shop_id: UUID | None = None, *, system: bool = False) -> SqlMarketingUow:
        return SqlMarketingUow(engine, "marketing", shop_id, system=system)

    return factory
