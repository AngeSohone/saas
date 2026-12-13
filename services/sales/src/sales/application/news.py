"""The shop announces a product on WhatsApp, directly, to the customers who said yes.

Only a customer whose consent is `granted` receives it (a refusal or a STOP is never overridden), and
each message is a Meta-approved template. Only owners publish (ADR-0009). Messages go out one by one:
a customer whose message fails does not stop the others.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from gnango_kernel.errors import DomainError, NotFound
from gnango_kernel.permissions import Actor, Permission

from sales.application.ports import NewsMessenger, UowFactory

log = logging.getLogger(__name__)
MAX_RECIPIENTS = 500  # one announcement; beyond that, Meta's sending limits are the next wall
ENGLISH = frozenset({"GH", "NG", "GB", "US", "KE"})  # the news template exists in French and English


@dataclass(frozen=True)
class NewsResult:
    audience: int
    sent: int
    failed: int


@dataclass(frozen=True)
class CountNewsAudience:
    uow: UowFactory

    def __call__(self, actor: Actor) -> int:
        actor.require(Permission.CAMPAIGNS_PUBLISH)
        with self.uow(actor.shop_id) as uow:
            return len(uow.customers.with_whatsapp_consent(limit=MAX_RECIPIENTS))


@dataclass(frozen=True)
class SendProductNews:
    uow: UowFactory
    messenger: NewsMessenger
    link: Callable[[UUID, UUID], str]  # (shop id, product id) -> the page the customer opens

    def __call__(self, actor: Actor, product_id: UUID) -> NewsResult:
        actor.require(Permission.CAMPAIGNS_PUBLISH)
        with self.uow(actor.shop_id) as uow:
            shop = uow.shops.get(actor.shop_id)
            product = uow.products.get(product_id)
            if shop is None or product is None:
                raise NotFound("product not found")
            if not product.active:
                raise DomainError("this product is not for sale", code="PRODUCT_INACTIVE")
            recipients = uow.customers.with_whatsapp_consent(limit=MAX_RECIPIENTS)
        link = self.link(actor.shop_id, product_id)
        language = "en" if (shop.country or "") in ENGLISH else "fr"
        sent = failed = 0
        for customer in recipients:
            try:
                self.messenger.send_news(
                    phone=customer.phone,
                    shop_name=shop.name,
                    product_name=product.name,
                    link=link,
                    language=language,
                )
                sent += 1
            except DomainError as e:
                if getattr(e, "code", "") == "WHATSAPP_UNAVAILABLE":
                    raise  # not set up at all: tell the owner instead of counting every customer as failed
                failed += 1
                log.warning("news to customer %s not sent: %s", customer.id, e)
        return NewsResult(audience=len(recipients), sent=sent, failed=failed)
