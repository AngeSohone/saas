"""Emails about an order, sent by the worker from the order's own events.

`sales.order.paid.v1`: thanks, the order is received and being prepared for delivery.
`sales.order.shipped.v1`: the carrier and the tracking code. Only Europe shops send them, only when the
customer gave an address, and a failure (provider down) raises: the message is retried and the inbox does
not remember it.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sales.application.ports import OrderMailer, UowFactory
from sales.application.projections import CONSUMER

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class OnOrderEmail:
    uow: UowFactory
    mailer: OrderMailer
    web_url: str

    def __call__(self, envelope: dict[str, Any]) -> None:
        shop_id = UUID(envelope["shopid"])
        with self.uow(shop_id) as uow:
            if uow.inbox_seen(envelope["id"], CONSUMER):
                return
            order = uow.orders.get(UUID(envelope["subject"]))
            shop = uow.shops.get(shop_id)
            if order and shop and shop.collects_email() and order.buyer.email:
                url = f"{self.web_url.rstrip('/')}/o/{order.token}"
                if envelope["type"] == "sales.order.shipped.v1":
                    self.mailer.send_shipped(order=order, shop=shop, status_url=url)
                else:
                    self.mailer.send_received(order=order, shop=shop, status_url=url)
            uow.mark_inbox(envelope["id"], CONSUMER, envelope["type"])
            uow.commit()
