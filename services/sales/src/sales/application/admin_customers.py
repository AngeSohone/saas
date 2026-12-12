"""Platform administrators: the customers of every shop.

Each shop keeps its own customer records; the same person (same phone number) can be a customer of several
shops. Administrators read across shops (a system unit of work, read only) and see which shops share a
person. Shop owners and sellers never get this view.
"""

from __future__ import annotations

from contextlib import suppress
from dataclasses import dataclass
from uuid import UUID

from gnango_kernel.errors import NotFound, PermissionDenied

from sales.application.customers import page_size
from sales.application.ports import UowFactory
from sales.domain.model import Customer
from sales.domain.phone import InvalidPhone, normalise_phone


@dataclass(frozen=True)
class Operator:
    user_id: UUID
    is_admin: bool

    def require_admin(self) -> None:
        if not self.is_admin:
            raise PermissionDenied("platform administrators only")


@dataclass(frozen=True)
class AdminCustomer:
    customer: Customer
    shop_name: str


@dataclass(frozen=True)
class AdminCustomerDetail:
    customer: Customer
    shop_name: str
    other_shops: list[AdminCustomer]  # the same person's records in the other shops


@dataclass(frozen=True)
class AdminListCustomers:
    uow: UowFactory

    def __call__(
        self, operator: Operator, *, q: str | None, after: UUID | None, limit: int
    ) -> list[AdminCustomer]:
        operator.require_admin()
        q = (q or "").strip() or None
        if q and any(c.isdigit() for c in q) and not any(c.isalpha() for c in q) and q.startswith("+"):
            with suppress(InvalidPhone):  # else a partial number: searched as typed
                q = normalise_phone(q, None)
        with self.uow(system=True) as uow:
            found = uow.customers.search(q=q, after=after, limit=page_size(limit))
            return [AdminCustomer(c, _shop_name(uow, c.shop_id)) for c in found]


@dataclass(frozen=True)
class AdminGetCustomer:
    uow: UowFactory

    def __call__(self, operator: Operator, customer_id: UUID) -> AdminCustomerDetail:
        operator.require_admin()
        with self.uow(system=True) as uow:
            customer = uow.customers.get(customer_id)
            if customer is None:
                raise NotFound("customer not found")
            others = [c for c in uow.customers.same_person(customer.phone) if c.id != customer.id]
            return AdminCustomerDetail(
                customer,
                _shop_name(uow, customer.shop_id),
                [AdminCustomer(c, _shop_name(uow, c.shop_id)) for c in others],
            )


def _shop_name(uow, shop_id: UUID) -> str:  # type: ignore[no-untyped-def]
    shop = uow.shops.get(shop_id)
    return shop.name if shop else ""
