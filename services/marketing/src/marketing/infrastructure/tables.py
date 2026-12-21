from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from gnango_db.base import Timestamped
from gnango_messaging.tables import InboxMessage, OutboxMessage  # noqa: F401
from sqlalchemy import JSON, DateTime
from sqlalchemy.orm import registry
from sqlmodel import Field, SQLModel


class Table(SQLModel, registry=registry()):
    """Own registry and metadata: services share no schema (and tests import several)."""


class ShopProfileRow(Timestamped, Table, table=True):
    __tablename__ = "shop_profiles"

    shop_id: UUID = Field(primary_key=True)
    name: str = Field(default="", max_length=120)
    currency: str | None = Field(default=None, max_length=3)
    features: list[str] = Field(default_factory=list, sa_type=JSON)
    facebook_catalog_id: str | None = Field(default=None, max_length=64)
    whatsapp_catalog_id: str | None = Field(default=None, max_length=64)
    tiktok_shop_id: str | None = Field(default=None, max_length=64)
    login_verified: list[str] = Field(default_factory=list, sa_type=JSON)
    whatsapp_group_link: str | None = Field(default=None, max_length=300)
    whatsapp_channel_id: str | None = Field(default=None, max_length=100)
    social_profiles: dict[str, str] = Field(default_factory=dict, sa_type=JSON)
    meta_token_sealed: str | None = Field(default=None, max_length=1000)
    meta_token_hint: str | None = Field(default=None, max_length=20)
    meta_token_expires_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    tiktok_token_sealed: str | None = Field(default=None, max_length=2000)
    page_id: str | None = Field(default=None, max_length=64)
    page_name: str | None = Field(default=None, max_length=200)
    instagram_id: str | None = Field(default=None, max_length=64)
    instagram_name: str | None = Field(default=None, max_length=200)
    page_token_sealed: str | None = Field(default=None, max_length=1000)
    tiktok_token_expires_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    version: int = 1


class ProductRefRow(Timestamped, Table, table=True):
    __tablename__ = "product_refs"

    product_id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    name: str = Field(max_length=200)
    description: str | None = None
    brand: str | None = Field(default=None, max_length=120)
    images: list[str] = Field(default_factory=list, sa_type=JSON)
    active: bool = True
    variants: dict[str, Any] = Field(
        default_factory=dict, sa_type=JSON
    )  # variant id -> sku/attributes/prices
    version: int = 0  # catalog product version (aggregateversion of the last event applied)


class VariantRefRow(Timestamped, Table, table=True):
    __tablename__ = "variant_refs"

    variant_id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    product_id: UUID = Field(index=True)


class CampaignRow(Timestamped, Table, table=True):
    __tablename__ = "campaigns"

    id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    supply_id: UUID | None = Field(default=None, unique=True)
    product_id: UUID | None = Field(default=None, unique=True)
    catalog: bool = False
    created_at: datetime = Field(sa_type=DateTime(timezone=True))
    status: str = Field(max_length=20)
    items: list[dict[str, Any]] = Field(default_factory=list, sa_type=JSON)
    publications: list[dict[str, Any]] = Field(default_factory=list, sa_type=JSON)
    version: int = 1


class SocialPostRow(Timestamped, Table, table=True):
    __tablename__ = "social_posts"

    id: UUID = Field(primary_key=True)
    shop_id: UUID = Field(index=True)
    text: str = ""
    images: list[str] = Field(default_factory=list, sa_type=JSON)
    link: str | None = Field(default=None, max_length=1000)
    product_id: UUID | None = None
    networks: list[str] = Field(default_factory=list, sa_type=JSON)
    status: str = Field(max_length=12, index=True)
    scheduled_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), index=True)
    published_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    created_by: UUID | None = None
    created_at: datetime = Field(sa_type=DateTime(timezone=True))
    results: list[dict[str, Any]] = Field(default_factory=list, sa_type=JSON)
    version: int = 1
