"""The owner's own posts and the comments under them: written in Gnango, published on the shop's Facebook
Page and Instagram account (the owner's accounts, not a catalogue), now or later."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from urllib.parse import urlparse
from uuid import UUID

from gnango_kernel.errors import DomainError
from gnango_kernel.events import AggregateRoot
from gnango_kernel.ids import new_id

TEXT_MAX = 2200  # Instagram's caption limit, the strictest
IMAGES_MAX = 10
NETWORKS = ("facebook", "instagram")


class InvalidPost(DomainError):
    code = "INVALID_POST"


class PostStatus(StrEnum):
    DRAFT = "draft"
    SCHEDULED = "scheduled"
    PUBLISHED = "published"
    PARTIAL = "partial"  # on one network, refused on the other
    FAILED = "failed"


@dataclass
class NetworkResult:
    network: str
    post_id: str | None = None
    url: str | None = None
    error: str | None = None


def _https(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme != "https" or not parsed.hostname or len(url) > 1000:
        raise InvalidPost("photos and links must be https addresses", field="images")
    return url.strip()


@dataclass
class SocialPost(AggregateRoot):
    id: UUID
    shop_id: UUID
    text: str
    images: tuple[str, ...]
    networks: tuple[str, ...]
    created_at: datetime
    created_by: UUID | None = None
    link: str | None = None
    product_id: UUID | None = None  # the product the post talks about (its page is the link)
    status: PostStatus = PostStatus.DRAFT
    scheduled_at: datetime | None = None
    published_at: datetime | None = None
    results: list[NetworkResult] = field(default_factory=list)
    version: int = 1

    @classmethod
    def compose(
        cls,
        *,
        shop_id: UUID,
        text: str,
        images: list[str],
        networks: list[str],
        now: datetime,
        by: UUID | None,
        link: str | None = None,
        product_id: UUID | None = None,
        scheduled_at: datetime | None = None,
    ) -> SocialPost:
        text = (text or "").strip()
        photos = tuple(dict.fromkeys(_https(u) for u in images))
        chosen = tuple(dict.fromkeys(networks))
        if not chosen or any(n not in NETWORKS for n in chosen):
            raise InvalidPost("choose Facebook, Instagram or both", field="networks")
        if len(text) > TEXT_MAX:
            raise InvalidPost(f"the text is limited to {TEXT_MAX} characters", field="text")
        if not text and not photos:
            raise InvalidPost("write something or add a photo", field="text")
        if len(photos) > IMAGES_MAX:
            raise InvalidPost(f"at most {IMAGES_MAX} photos", field="images")
        if "instagram" in chosen and not photos:
            raise InvalidPost("Instagram needs at least one photo", field="images")
        if scheduled_at is not None and scheduled_at <= now:
            raise InvalidPost("choose a time in the future", field="scheduled_at")
        return cls(
            new_id(), shop_id, text, photos, chosen, now, by,
            link=_https(link) if link else None, product_id=product_id,
            status=PostStatus.SCHEDULED if scheduled_at else PostStatus.DRAFT, scheduled_at=scheduled_at,
        )  # fmt: skip

    @property
    def caption(self) -> str:
        """What goes out as the text: the owner's words, then the link that sells."""
        return f"{self.text}\n\n{self.link}".strip() if self.link else self.text

    def can_change(self) -> bool:
        return self.status in (PostStatus.DRAFT, PostStatus.SCHEDULED, PostStatus.FAILED)

    def record_results(self, results: list[NetworkResult], now: datetime) -> None:
        self.results = results
        done = [r for r in results if r.post_id]
        if len(done) == len(results):
            self.status, self.published_at = PostStatus.PUBLISHED, now
        elif done:
            self.status, self.published_at = PostStatus.PARTIAL, now
        else:
            self.status = PostStatus.FAILED
        self.scheduled_at = None if done else self.scheduled_at


@dataclass(frozen=True)
class Comment:
    id: str
    network: str
    post_id: str
    post_excerpt: str
    author: str
    text: str
    created_at: datetime
    replied: bool = False  # the page / account already answered it
    replies: tuple[str, ...] = ()
