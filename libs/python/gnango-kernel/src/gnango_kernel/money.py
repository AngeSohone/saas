"""Money in integer minor units (ADR-0004).

XOF has no minor unit (exponent 0); EUR and USD have cents (exponent 2).
EUR <-> XOF uses the fixed CFA franc parity 1 EUR = 655.957 XOF.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal
from enum import StrEnum

from gnango_kernel.errors import DomainError

EUR_XOF_PARITY = Decimal("655.957")


class Currency(StrEnum):
    XOF = "XOF"
    EUR = "EUR"
    USD = "USD"

    @property
    def exponent(self) -> int:
        return 0 if self is Currency.XOF else 2


class CurrencyMismatch(DomainError):
    code = "CURRENCY_MISMATCH"


class InvalidAmount(DomainError):
    code = "INVALID_AMOUNT"


def _round_to_int(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_EVEN))


@dataclass(frozen=True, slots=True, order=False)
class Money:
    amount_minor: int
    currency: Currency

    def __post_init__(self) -> None:
        if isinstance(self.amount_minor, bool) or not isinstance(self.amount_minor, int):
            raise InvalidAmount(f"amount_minor must be an int, got {self.amount_minor!r}")
        if not isinstance(self.currency, Currency):
            object.__setattr__(self, "currency", Currency(self.currency))

    # -- construction -------------------------------------------------------
    @classmethod
    def zero(cls, currency: Currency) -> Money:
        return cls(0, currency)

    @classmethod
    def of(cls, amount: Decimal | int | str, currency: Currency | str) -> Money:
        """Build from major units ("15000" XOF, "22.87" EUR), rounding half-even."""
        cur = Currency(currency)
        minor = Decimal(str(amount)) * (Decimal(10) ** cur.exponent)
        return cls(_round_to_int(minor), cur)

    # -- queries ------------------------------------------------------------
    def to_decimal(self) -> Decimal:
        return Decimal(self.amount_minor) / (Decimal(10) ** self.currency.exponent)

    def is_zero(self) -> bool:
        return self.amount_minor == 0

    def is_negative(self) -> bool:
        return self.amount_minor < 0

    # -- arithmetic ---------------------------------------------------------
    def _same(self, other: Money) -> None:
        if not isinstance(other, Money):
            raise TypeError(f"cannot combine Money with {type(other).__name__}")
        if other.currency is not self.currency:
            raise CurrencyMismatch(f"{self.currency} vs {other.currency}")

    def __add__(self, other: Money) -> Money:
        self._same(other)
        return Money(self.amount_minor + other.amount_minor, self.currency)

    def __sub__(self, other: Money) -> Money:
        self._same(other)
        return Money(self.amount_minor - other.amount_minor, self.currency)

    def __neg__(self) -> Money:
        return Money(-self.amount_minor, self.currency)

    def __lt__(self, other: Money) -> bool:
        self._same(other)
        return self.amount_minor < other.amount_minor

    def __le__(self, other: Money) -> bool:
        self._same(other)
        return self.amount_minor <= other.amount_minor

    def __gt__(self, other: Money) -> bool:
        self._same(other)
        return self.amount_minor > other.amount_minor

    def __ge__(self, other: Money) -> bool:
        self._same(other)
        return self.amount_minor >= other.amount_minor

    def times(self, factor: Decimal | int) -> Money:
        return Money(_round_to_int(Decimal(self.amount_minor) * Decimal(factor)), self.currency)

    def divided_by(self, divisor: Decimal | int) -> Money:
        if Decimal(divisor) == 0:
            raise InvalidAmount("division by zero")
        return Money(_round_to_int(Decimal(self.amount_minor) / Decimal(divisor)), self.currency)

    def allocate(self, weights: Sequence[int]) -> list[Money]:
        """Split into parts proportional to weights; parts always sum exactly to self.

        Largest-remainder method, so no minor unit is lost or created.
        """
        if not weights or any(w < 0 for w in weights):
            raise InvalidAmount("weights must be non-negative and non-empty")
        total = sum(weights)
        if total == 0:
            weights = [1] * len(weights)
            total = len(weights)
        sign = -1 if self.amount_minor < 0 else 1
        amount = abs(self.amount_minor)
        raw = [amount * w for w in weights]
        parts = [r // total for r in raw]
        remainders = sorted(range(len(raw)), key=lambda i: (-(raw[i] % total), i))
        for i in remainders[: amount - sum(parts)]:
            parts[i] += 1
        return [Money(sign * p, self.currency) for p in parts]

    def __str__(self) -> str:
        return f"{self.to_decimal():.{self.currency.exponent}f} {self.currency}"

    def as_dict(self) -> dict[str, object]:
        return {"amount": self.amount_minor, "currency": self.currency.value}


@dataclass(frozen=True, slots=True)
class ExchangeRate:
    """1 unit of `source` = `rate` units of `target` (major units)."""

    source: Currency
    target: Currency
    rate: Decimal

    def __post_init__(self) -> None:
        if self.rate <= 0:
            raise InvalidAmount("exchange rate must be positive")

    @classmethod
    def fixed(cls, source: Currency, target: Currency) -> ExchangeRate:
        """Rates that never change: identity and the EUR/XOF parity."""
        if source is target:
            return cls(source, target, Decimal(1))
        if (source, target) == (Currency.EUR, Currency.XOF):
            return cls(source, target, EUR_XOF_PARITY)
        if (source, target) == (Currency.XOF, Currency.EUR):
            return cls(source, target, Decimal(1) / EUR_XOF_PARITY)
        raise DomainError(f"no fixed rate for {source}->{target}", code="NO_FIXED_RATE")

    def convert(self, money: Money) -> Money:
        if money.currency is not self.source:
            raise CurrencyMismatch(f"rate is for {self.source}, got {money.currency}")
        return Money.of(money.to_decimal() * self.rate, self.target)
