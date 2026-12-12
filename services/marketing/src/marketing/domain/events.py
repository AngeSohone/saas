from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID

from gnango_kernel.events import DomainEvent


@dataclass(frozen=True, kw_only=True)
class CampaignDrafted(DomainEvent):
    TYPE = "marketing.campaign.drafted.v1"
    supply_id: UUID | None = None  # a reception's campaign…
    product_id: UUID | None = None  # …or a single product's
    variants: list[str] = field(default_factory=list)


@dataclass(frozen=True, kw_only=True)
class CampaignPublished(DomainEvent):
    TYPE = "marketing.campaign.published.v1"
    supply_id: UUID | None = None
    product_id: UUID | None = None
    channel: str
    published: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    sandbox: bool = False
