"""The shop's charges (rent, salaries, transport…): what the owner spends besides the stock, so the monthly
report can show the result after charges. Business plan, owner only."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from gnango_kernel.errors import NotFound
from gnango_kernel.money import Money
from gnango_kernel.permissions import Actor, Permission

from sales.application.analytics import require_analytics
from sales.application.ports import UowFactory
from sales.domain.model import Expense, ExpenseCategory

PAGE_MAX = 500


@dataclass(frozen=True)
class RecordExpense:
    uow: UowFactory

    def __call__(
        self, actor: Actor, *, spent_on: date, category: ExpenseCategory, label: str, amount_minor: int
    ) -> Expense:
        actor.require(Permission.COST_READ)
        with self.uow(actor.shop_id) as uow:
            currency = require_analytics(uow, actor)
            expense = Expense.record(
                shop_id=actor.shop_id,
                spent_on=spent_on,
                category=category,
                label=label,
                amount=Money(amount_minor, currency),
                by=actor.user_id,
            )
            uow.expenses.add(expense)
            uow.commit()
        return expense


@dataclass(frozen=True)
class ListExpenses:
    uow: UowFactory

    def __call__(self, actor: Actor, *, start: date, end: date) -> list[Expense]:
        actor.require(Permission.COST_READ)
        with self.uow(actor.shop_id) as uow:
            require_analytics(uow, actor)
            return uow.expenses.between(start, end)[:PAGE_MAX]


@dataclass(frozen=True)
class DeleteExpense:
    uow: UowFactory

    def __call__(self, actor: Actor, expense_id: UUID) -> None:
        actor.require(Permission.COST_READ)
        with self.uow(actor.shop_id) as uow:
            require_analytics(uow, actor)
            if uow.expenses.get(expense_id) is None:
                raise NotFound("charge not found")
            uow.expenses.delete(expense_id)
            uow.commit()
