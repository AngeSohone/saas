from __future__ import annotations

from gnango_kernel.money import Currency, Money
from pydantic import BaseModel, ConfigDict, Field


class MoneyModel(BaseModel):
    """`amount` is in minor units: XOF francs, EUR/USD cents."""

    model_config = ConfigDict(json_schema_extra={"example": {"amount": 15000, "currency": "XOF"}})

    amount: int = Field(description="Amount in minor units (XOF has none; EUR/USD cents)")
    currency: Currency

    def to_money(self) -> Money:
        return Money(self.amount, self.currency)

    @classmethod
    def of(cls, money: Money | None) -> MoneyModel | None:
        return None if money is None else cls(amount=money.amount_minor, currency=money.currency)
