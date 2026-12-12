"""The customer's WhatsApp consent: the shop records it, asks for it with a Meta-approved message, and the
customer's answer (or STOP) on WhatsApp settles it.

Marketing messages go only to a customer whose consent is `granted`; a refusal or a STOP is kept so that
nobody asks or messages them again. Consent is per shop (each shop has its own customer record).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from gnango_kernel.clock import Clock
from gnango_kernel.errors import DomainError, NotFound
from gnango_kernel.permissions import Actor, Permission

from sales.application.ports import ConsentMessenger, UowFactory
from sales.domain.model import ConsentSource, Customer
from sales.domain.phone import InvalidPhone, normalise_phone

log = logging.getLogger(__name__)
ENGLISH = frozenset({"GH", "NG", "GB", "US", "KE"})  # the opt-in template exists in French and English


@dataclass(frozen=True)
class SetWhatsAppConsent:
    """The shop records what the customer told them (in person, by phone), or that they stopped."""

    uow: UowFactory
    clock: Clock

    def __call__(self, actor: Actor, customer_id: UUID, *, granted: bool) -> Customer:
        actor.require(Permission.CUSTOMERS_WRITE)
        now = self.clock.now()
        with self.uow(actor.shop_id) as uow:
            customer = uow.customers.get(customer_id, for_update=True)
            if customer is None:
                raise NotFound("customer not found")
            changed = (
                customer.agree_whatsapp(ConsentSource.SHOP, now)
                if granted
                else customer.refuse_whatsapp(now, stop=True)
            )
            if changed:
                uow.customers.save(customer)
                uow.commit()
        return customer


@dataclass(frozen=True)
class RequestWhatsAppConsent:
    """Sends the opt-in message (a template approved by Meta): the customer answers Yes or No on WhatsApp."""

    uow: UowFactory
    clock: Clock
    messenger: ConsentMessenger

    def __call__(self, actor: Actor, customer_id: UUID) -> Customer:
        actor.require(Permission.CUSTOMERS_WRITE)
        now = self.clock.now()
        with self.uow(actor.shop_id) as uow:
            customer = uow.customers.get(customer_id, for_update=True)
            shop = uow.shops.get(actor.shop_id)
            if customer is None or shop is None:
                raise NotFound("customer not found")
            if not customer.can_be_asked_for_whatsapp():
                raise DomainError(
                    "this customer already answered",
                    code="CONSENT_NOT_ASKABLE",
                    state=customer.whatsapp_consent.value,
                )
            self.messenger.send_optin(  # first: a message that was not sent is not recorded as asked
                phone=customer.phone,
                shop_name=shop.name,
                customer_id=customer.id,
                language="en" if (shop.country or "") in ENGLISH else "fr",
            )
            customer.request_whatsapp_consent(now)
            uow.customers.save(customer)
            uow.commit()
        return customer


@dataclass(frozen=True)
class HandleWhatsAppReplies:
    """The webhook: yes / no to the opt-in message (bound to one customer by the button payload), or STOP
    (any customer record of that phone number, in every shop)."""

    uow: UowFactory
    clock: Clock
    parse: Callable[[dict[str, Any]], list[dict[str, Any]]]

    def __call__(self, body: dict[str, Any]) -> int:
        applied = 0
        for reply in self.parse(body):
            try:
                phone = normalise_phone(reply["phone"], None)
            except InvalidPhone:
                continue
            applied += self._apply(reply, phone)
        return applied

    def _apply(self, reply: dict[str, Any], phone: str) -> int:
        now = self.clock.now()
        with self.uow(system=True) as uow:
            if reply["answer"] == "stop":
                targets = [(c.shop_id, c.id) for c in uow.customers.same_person(phone)]
            else:
                try:
                    found = uow.customers.get(UUID(str(reply["customer_id"])))
                except ValueError:
                    found = None
                targets = [(found.shop_id, found.id)] if found and found.phone == phone else []
        count = 0
        for shop_id, customer_id in targets:
            with self.uow(shop_id) as uow:
                customer = uow.customers.get(customer_id, for_update=True)
                if customer is None:
                    continue
                if reply["answer"] == "yes":
                    # only an answer to a request we sent: an unsolicited "yes" is not consent
                    changed = customer.agree_whatsapp(ConsentSource.REPLY, now) if _asked(customer) else False
                elif reply["answer"] == "no":
                    changed = customer.refuse_whatsapp(now) if _asked(customer) else False
                else:
                    changed = customer.refuse_whatsapp(now, stop=True)
                if changed:
                    uow.customers.save(customer)
                    uow.commit()
                    count += 1
        return count


def _asked(customer: Customer) -> bool:
    return customer.whatsapp_consent.value == "requested"
