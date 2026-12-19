"""The plans, edited by a platform admin: features, limits and monthly prices.

The code ships defaults (`PLANS`, `MONTHLY_PRICES`). What an admin saves is stored in `plan_settings` and
applied over them in the running process: right away in the one that saved it, within `REFRESH_SECONDS` in the
others.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from gnango_kernel.errors import DomainError
from gnango_kernel.money import Currency, Money

from account.application.integrations import Operator
from account.application.ports import UowFactory
from account.domain.billing import configure_prices
from account.domain.subscriptions import PLANS, Feature, Plan, PlanSpec, configure_plan

REFRESH_SECONDS = 30
MAX_MONTHLY_PRICE_MINOR = 100_000_000


class InvalidPlan(DomainError):
    code = "INVALID_PLAN"


@dataclass(frozen=True)
class PlanChange:
    plan: Plan
    features: frozenset[Feature]
    max_users: int | None
    max_products: int | None
    prices: dict[Currency, Money]  # monthly; none for the free demo


def _check(change: PlanChange) -> None:
    if change.max_users is not None and change.max_users < 1:
        raise InvalidPlan("a plan allows at least one user (leave empty for unlimited)", field="max_users")
    if change.max_products is not None and change.max_products < 1:
        raise InvalidPlan(
            "a plan allows at least one product (leave empty for unlimited)", field="max_products"
        )
    if change.plan is Plan.STARTER and change.prices:
        raise InvalidPlan("the demo plan is free", field="prices")
    if change.plan is not Plan.STARTER and not change.prices:
        raise InvalidPlan("give a monthly price in at least one currency", field="prices")
    for money in change.prices.values():
        if not 0 < money.amount_minor <= MAX_MONTHLY_PRICE_MINOR:
            raise InvalidPlan("a monthly price must be above zero", field="prices")


def apply(plan: Plan, data: dict[str, Any]) -> None:
    """Put one stored setting into the running process."""
    configure_plan(
        PlanSpec(
            plan,
            frozenset(Feature(f) for f in data["features"]),
            data.get("max_users"),
            data.get("max_products"),
        )
    )
    configure_prices(
        plan,
        {Currency(c): Money(int(minor), Currency(c)) for c, minor in (data.get("prices") or {}).items()},
    )


@dataclass(frozen=True)
class LoadPlanSettings:
    uow: UowFactory

    def __call__(self) -> None:
        with self.uow(system=True) as uow:
            stored = uow.plan_settings.all()
        for name, data in stored.items():
            try:
                apply(Plan(name), data)
            except (ValueError, KeyError):
                continue  # an unknown plan or feature (older or newer code): keep the defaults


@dataclass(frozen=True)
class UpdatePlan:
    uow: UowFactory

    def __call__(self, operator: Operator, change: PlanChange) -> PlanSpec:
        operator.require_admin()
        _check(change)
        data = {
            "features": sorted(change.features),
            "max_users": change.max_users,
            "max_products": change.max_products,
            "prices": {c.value: m.amount_minor for c, m in change.prices.items()},
        }
        with self.uow(system=True) as uow:
            uow.plan_settings.put(change.plan.value, data, operator.user_id)
            uow.commit()
        apply(change.plan, data)
        return PLANS[change.plan]
