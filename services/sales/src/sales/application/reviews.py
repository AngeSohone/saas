"""Customers' reviews of the products they paid for.

The customer receives an email (a few days after delivery, or after payment when nothing is shipped) with a
link to the order review page: `/review/<order token>`. The token is the proof that they bought: only a paid
order can be reviewed, one review per product and order (they may change it). The shop owner can hide a
review from the public page; the invitation is sent once per order.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from gnango_kernel.clock import Clock
from gnango_kernel.errors import NotFound
from gnango_kernel.permissions import Actor, Permission

from sales.application.orders import _by_token
from sales.application.ports import OrderMailer, UowFactory
from sales.domain.model import Order, OrderStatus, ProductRef, Review, ReviewSummary, ShopProfile

log = logging.getLogger(__name__)
INVITE_DELAY_DAYS = 5  # after delivery (or payment, when nothing was shipped)
PAGE = 50


def _products_of(order: Order) -> list[UUID]:
    seen: list[UUID] = []
    for line in order.lines:
        if line.product_id is not None and line.product_id not in seen:
            seen.append(line.product_id)
    return seen


@dataclass(frozen=True)
class ReviewItem:
    product_id: UUID
    name: str
    image: str | None
    review: Review | None


@dataclass(frozen=True)
class ReviewForm:
    order: Order
    shop: ShopProfile
    items: list[ReviewItem]
    shop_review: Review | None = None


@dataclass(frozen=True)
class GetReviewForm:
    """The page the invitation links to: the products of a paid order, with the customer's reviews."""

    uow: UowFactory

    def __call__(self, token: str) -> ReviewForm:
        order = _by_token(self.uow, token)
        if order.status is not OrderStatus.PAID:
            raise NotFound("order not found")
        with self.uow(order.shop_id) as uow:
            shop = uow.shops.get(order.shop_id) or ShopProfile(order.shop_id)
            mine = {r.product_id: r for r in uow.reviews.for_order(order.id)}
            items = []
            for product_id in _products_of(order):
                ref = uow.products.get(product_id)
                label = next((x.label for x in order.lines if x.product_id == product_id), "")
                items.append(
                    ReviewItem(
                        product_id,
                        ref.name if ref else label,
                        ref.images[0] if ref and ref.images else None,
                        mine.get(product_id),
                    )
                )
        return ReviewForm(order, shop, items, mine.get(order.shop_id))


@dataclass(frozen=True)
class SubmitReview:
    uow: UowFactory
    clock: Clock

    def __call__(self, token: str, product_id: UUID | None, rating: int, comment: str | None) -> Review:
        """`product_id` None: the review of the shop itself."""
        order = _by_token(self.uow, token)
        product_id = product_id or order.shop_id
        with self.uow(order.shop_id) as uow:
            review = uow.reviews.for_order_product(order.id, product_id)
            if review is None:
                review = Review.write(
                    order=order, product_id=product_id, rating=rating, comment=comment, now=self.clock.now()
                )
            else:
                review.edit(rating, comment)
            uow.reviews.upsert(review)
            uow.commit()
        return review


@dataclass(frozen=True)
class ProductReviews:
    summary: ReviewSummary
    reviews: list[Review]


@dataclass(frozen=True)
class ListProductReviews:
    """Public: what customers say about a product (hidden reviews left out)."""

    uow: UowFactory

    def __call__(self, shop_id: UUID, product_id: UUID) -> ProductReviews:
        with self.uow(shop_id) as uow:
            summary = uow.reviews.summaries([product_id]).get(product_id) or ReviewSummary(0, None)
            return ProductReviews(summary, uow.reviews.for_product(product_id, visible_only=True, limit=PAGE))


@dataclass(frozen=True)
class ListReviews:
    """Back-office: the shop's latest reviews, hidden ones included."""

    uow: UowFactory

    def __call__(self, actor: Actor, product_id: UUID | None = None) -> list[tuple[Review, str]]:
        actor.require(Permission.SALES_READ)
        with self.uow(actor.shop_id) as uow:
            reviews = (
                uow.reviews.for_product(product_id, visible_only=False, limit=PAGE)
                if product_id
                else uow.reviews.recent(limit=PAGE)
            )
            names: dict[UUID, str] = {}
            for r in reviews:
                ref: ProductRef | None = None if r.is_shop_review else uow.products.get(r.product_id)
                names[r.product_id] = "" if r.is_shop_review else (ref.name if ref else "—")
        return [(r, names[r.product_id]) for r in reviews]


@dataclass(frozen=True)
class HideReview:
    uow: UowFactory

    def __call__(self, actor: Actor, review_id: UUID, hidden: bool) -> Review:
        actor.require(Permission.ORDERS_MANAGE)
        with self.uow(actor.shop_id) as uow:
            review = uow.reviews.get(review_id)
            if review is None:
                raise NotFound("review not found")
            review.hidden = hidden
            uow.reviews.upsert(review)
            uow.commit()
        return review


@dataclass(frozen=True)
class InviteReviewers:
    """Worker, every hour: the customers whose order arrived a few days ago get the invitation email.

    An order is handled once: when the customer left no email (or the shop does not collect any) it is marked
    so it is not looked at again. A failure of the email provider leaves the order for the next run."""

    uow: UowFactory
    mailer: OrderMailer
    clock: Clock
    web_url: str
    delay_days: int = INVITE_DELAY_DAYS
    batch: int = 100

    def __call__(self) -> int:
        now = self.clock.now()
        with self.uow(system=True) as uow:
            due = [
                (o.shop_id, o.id)
                for o in uow.orders.due_for_review(now - timedelta(days=self.delay_days), self.batch)
            ]
        sent = 0
        for shop_id, order_id in due:
            with self.uow(shop_id) as uow:
                order = uow.orders.get(order_id, for_update=True)
                shop = uow.shops.get(shop_id)
                if order is None or order.review_invited_at is not None:
                    continue
                names = []
                for product_id in _products_of(order):
                    ref = uow.products.get(product_id)
                    if ref:
                        names.append(ref.name)
                if shop and shop.collects_email() and order.buyer.email and names:
                    url = f"{self.web_url.rstrip('/')}/review/{order.token}"
                    try:
                        self.mailer.send_review_invitation(
                            order=order, shop=shop, products=names, review_url=url
                        )
                    except Exception:
                        log.exception("review invitation failed", extra={"order": order.number})
                        continue
                    sent += 1
                order.review_invited_at = now
                uow.orders.save(order)
                uow.commit()
        return sent
