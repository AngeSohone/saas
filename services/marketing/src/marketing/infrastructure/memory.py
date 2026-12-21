from __future__ import annotations

import copy
from datetime import datetime
from uuid import UUID

from gnango_db.uow import InMemoryUnitOfWork, TrackingRepository
from gnango_kernel.errors import VersionConflict

from marketing.domain.model import Campaign, ProductRef, ShopProfile
from marketing.domain.social_posts import PostStatus, SocialPost


class _Shop:
    def __init__(self) -> None:
        self.campaigns: dict[UUID, Campaign] = {}
        self.products: dict[UUID, ProductRef] = {}
        self.profile: ShopProfile | None = None
        self.posts: dict[UUID, SocialPost] = {}


class MemSocialPosts(TrackingRepository):
    def __init__(self, s: _Shop, every: dict[UUID | None, _Shop]) -> None:
        super().__init__()
        self._s, self._every = s, every

    def get(self, post_id: UUID) -> SocialPost | None:
        found = self._s.posts.get(post_id)
        return self._track(copy.deepcopy(found)) if found else None

    def add(self, post: SocialPost) -> None:
        self._s.posts[post.id] = copy.deepcopy(post)
        self._track(post)

    def save(self, post: SocialPost) -> None:
        current = self._s.posts.get(post.id)
        if current is None or current.version != post.version:
            raise VersionConflict("stale post")
        post.version += 1
        self._s.posts[post.id] = copy.deepcopy(post)
        self._track(post)

    def delete(self, post_id: UUID) -> None:
        self._s.posts.pop(post_id, None)

    def search(self, *, limit: int) -> list[SocialPost]:
        found = sorted(self._s.posts.values(), key=lambda p: p.created_at, reverse=True)
        return [copy.deepcopy(p) for p in found[:limit]]

    def due(self, now: datetime, limit: int) -> list[SocialPost]:
        found = [
            p
            for s in self._every.values()
            for p in s.posts.values()
            if p.status is PostStatus.SCHEDULED and p.scheduled_at is not None and p.scheduled_at <= now
        ]
        found.sort(key=lambda p: p.scheduled_at or now)
        return [copy.deepcopy(p) for p in found[:limit]]


class MemCampaigns(TrackingRepository):
    def __init__(self, s: _Shop) -> None:
        super().__init__()
        self._s = s

    def get(self, campaign_id: UUID) -> Campaign | None:
        c = self._s.campaigns.get(campaign_id)
        return self._track(copy.deepcopy(c)) if c else None

    def for_supply(self, supply_id: UUID) -> Campaign | None:
        c = next((c for c in self._s.campaigns.values() if c.supply_id == supply_id), None)
        return self._track(copy.deepcopy(c)) if c else None

    def for_product(self, product_id: UUID) -> Campaign | None:
        c = next((c for c in self._s.campaigns.values() if c.product_id == product_id), None)
        return self._track(copy.deepcopy(c)) if c else None

    def for_catalog(self) -> Campaign | None:
        c = next((c for c in self._s.campaigns.values() if c.catalog), None)
        return self._track(copy.deepcopy(c)) if c else None

    def add(self, campaign: Campaign) -> None:
        self._s.campaigns[campaign.id] = copy.deepcopy(campaign)
        self._track(campaign)

    def save(self, campaign: Campaign) -> None:
        current = self._s.campaigns.get(campaign.id)
        if current is None or current.version != campaign.version:
            raise VersionConflict("stale campaign")
        campaign.version += 1
        self._s.campaigns[campaign.id] = copy.deepcopy(campaign)
        self._track(campaign)

    def search(self, *, after: UUID | None, limit: int) -> list[Campaign]:
        items = sorted(self._s.campaigns.values(), key=lambda c: c.id, reverse=True)
        return [copy.deepcopy(c) for c in items if after is None or c.id < after][:limit]


class MemProducts:
    def __init__(self, s: _Shop) -> None:
        self._s = s

    def get(self, product_id: UUID, *, lock: bool = False) -> ProductRef | None:
        return copy.deepcopy(self._s.products.get(product_id))

    def active(self, limit: int) -> list[ProductRef]:
        found = sorted((p for p in self._s.products.values() if p.active), key=lambda p: p.name)
        return [copy.deepcopy(p) for p in found[:limit]]

    def by_variant(self, variant_id: UUID) -> ProductRef | None:
        found = next((p for p in self._s.products.values() if variant_id in p.variants), None)
        return copy.deepcopy(found)

    def upsert(self, product: ProductRef) -> None:
        self._s.products[product.product_id] = copy.deepcopy(product)


class MemShops:
    def __init__(self, s: _Shop, every: dict[UUID | None, _Shop] | None = None) -> None:
        self._s, self._every = s, every or {}

    def get(self, shop_id: UUID) -> ShopProfile | None:
        return copy.deepcopy(self._s.profile)

    def lock(self, shop_id: UUID) -> ShopProfile:
        return self.get(shop_id) or ShopProfile(shop_id)

    def upsert(self, shop: ShopProfile) -> None:
        self._s.profile = copy.deepcopy(shop)

    def expiring_tiktok_tokens(self, before: datetime) -> list[UUID]:
        return [
            s.profile.shop_id
            for s in self._every.values()
            if s.profile is not None
            and s.profile.tiktok_token_expires_at is not None
            and s.profile.tiktok_token_expires_at < before
        ]

    def expiring_tokens(self, before: datetime) -> list[UUID]:
        return [
            s.profile.shop_id
            for s in self._every.values()
            if s.profile is not None
            and s.profile.meta_token_expires_at is not None
            and s.profile.meta_token_expires_at < before
        ]

    def holders_of(self, external_ids: set[str]) -> set[UUID]:
        return {
            s.profile.shop_id
            for s in self._every.values()
            if s.profile is not None and s.profile.linked_ids() & external_ids
        }


class InMemoryMarketingUow(InMemoryUnitOfWork):
    def __init__(self) -> None:
        super().__init__()
        self._shops: dict[UUID | None, _Shop] = {}

    def __call__(self, shop_id: UUID | None = None, *, system: bool = False) -> InMemoryMarketingUow:
        shop = self._shops.setdefault(shop_id, _Shop())
        self.campaigns, self.products = MemCampaigns(shop), MemProducts(shop)
        self.shops = MemShops(shop, self._shops)
        self.social_posts = MemSocialPosts(shop, self._shops)
        return self

    def _repositories(self) -> list[TrackingRepository]:
        return [self.campaigns, self.social_posts]
