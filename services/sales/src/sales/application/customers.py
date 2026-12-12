"""The customer book: one per shop, a customer per phone number, with their social accounts."""

from __future__ import annotations

from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from gnango_kernel.clock import Clock
from gnango_kernel.errors import AlreadyExists, NotFound, VersionConflict
from gnango_kernel.permissions import Actor, Permission

from sales.application.ports import SalesUnitOfWork, UowFactory
from sales.domain.model import SOCIAL_CHANNELS, Channel, Customer, ShopProfile
from sales.domain.phone import InvalidPhone, normalise_phone

MAX_PAGE = 100


def page_size(limit: int) -> int:
    return max(1, min(limit, MAX_PAGE))


def _country(uow: SalesUnitOfWork, shop_id: UUID) -> str | None:
    shop = uow.shops.get(shop_id)
    return shop.country if shop else None


def _require_free_email(uow: SalesUnitOfWork, email: str | None, own_id: UUID | None) -> None:
    """One customer per email in a shop: a second one would split the history of the same person."""
    mail = (email or "").strip().lower()
    if mail and (other := uow.customers.by_email(mail)) is not None and other.id != own_id:
        raise AlreadyExists("another customer has this email", code="EMAIL_TAKEN", customer_id=other.id)


def customer_for(
    uow: SalesUnitOfWork,
    shop: ShopProfile,
    *,
    phone: str,
    name: str,
    channel: Channel,
    handle: str | None,
    now: datetime,
) -> Customer:
    """The customer with this phone number, created on their first order; the order fills in the gaps
    (name, the social account it came from)."""
    e164 = normalise_phone(phone, shop.country)
    customer = uow.customers.by_phone(e164, for_update=True)
    if customer is None:
        socials = {channel.value: handle} if handle and channel in SOCIAL_CHANNELS else {}
        customer = Customer.create(shop_id=shop.shop_id, phone=e164, name=name, now=now, socials=socials)
        uow.customers.add(customer)
    elif customer.learn(name=name, channel=channel, handle=handle):
        uow.customers.save(customer)
    return customer


@dataclass(frozen=True)
class ListCustomers:
    uow: UowFactory

    def __call__(self, actor: Actor, *, q: str | None, after: UUID | None, limit: int) -> list[Customer]:
        actor.require(Permission.CUSTOMERS_READ)
        q = (q or "").strip() or None
        with self.uow(actor.shop_id) as uow:
            if q and any(c.isdigit() for c in q) and not any(c.isalpha() for c in q):
                with suppress(InvalidPhone):  # typed the local way: its E.164 form (else a partial number)
                    q = normalise_phone(q, _country(uow, actor.shop_id))
            return uow.customers.search(q=q, after=after, limit=page_size(limit))


@dataclass(frozen=True)
class GetCustomer:
    uow: UowFactory

    def __call__(self, actor: Actor, customer_id: UUID) -> Customer:
        actor.require(Permission.CUSTOMERS_READ)
        with self.uow(actor.shop_id) as uow:
            customer = uow.customers.get(customer_id)
        if customer is None:
            raise NotFound("customer not found")
        return customer


@dataclass(frozen=True)
class CreateCustomer:
    uow: UowFactory
    clock: Clock

    def __call__(
        self,
        actor: Actor,
        *,
        phone: str,
        name: str,
        email: str | None = None,
        socials: dict[str, str | None] | None = None,
        notes: str | None = None,
    ) -> Customer:
        actor.require(Permission.CUSTOMERS_WRITE)
        with self.uow(actor.shop_id) as uow:
            e164 = normalise_phone(phone, _country(uow, actor.shop_id))
            if (existing := uow.customers.by_phone(e164)) is not None:
                raise AlreadyExists(
                    "a customer already has this phone number", code="PHONE_TAKEN", customer_id=existing.id
                )
            _require_free_email(uow, email, None)
            customer = Customer.create(
                shop_id=actor.shop_id,
                phone=e164,
                name=name,
                now=self.clock.now(),
                email=email,
                socials=socials,
                notes=notes,
            )
            uow.customers.add(customer)
            uow.commit()
        return customer


@dataclass(frozen=True)
class UpdateCustomer:
    uow: UowFactory

    def __call__(
        self,
        actor: Actor,
        customer_id: UUID,
        *,
        expected_version: int | None,
        name: str,
        email: str | None,
        socials: dict[str, str | None],
        notes: str | None,
    ) -> Customer:
        actor.require(Permission.CUSTOMERS_WRITE)
        with self.uow(actor.shop_id) as uow:
            customer = uow.customers.get(customer_id, for_update=True)
            if customer is None:
                raise NotFound("customer not found")
            if expected_version is not None and customer.version != expected_version:
                raise VersionConflict("the customer was modified by someone else")
            _require_free_email(uow, email, customer.id)
            customer.update(name=name, email=email, socials=socials, notes=notes)
            uow.customers.save(customer)
            uow.commit()
        return customer
