from decimal import Decimal

import pytest
from gnango_kernel.money import Currency, CurrencyMismatch, ExchangeRate, InvalidAmount, Money
from hypothesis import given
from hypothesis import strategies as st


def xof(n: int) -> Money:
    return Money(n, Currency.XOF)


def test_xof_has_no_minor_unit_and_eur_has_cents():
    assert Money.of("15000", "XOF") == xof(15000)
    assert Money.of("22.87", "EUR") == Money(2287, Currency.EUR)


def test_amounts_round_half_even():
    assert Money.of("0.125", "EUR").amount_minor == 12
    assert Money.of("0.135", "EUR").amount_minor == 14


def test_money_rejects_floats_and_bools():
    with pytest.raises(InvalidAmount):
        Money(1.5, Currency.EUR)  # type: ignore[arg-type]
    with pytest.raises(InvalidAmount):
        Money(True, Currency.EUR)  # type: ignore[arg-type]


def test_cannot_add_different_currencies():
    with pytest.raises(CurrencyMismatch):
        xof(100) + Money(100, Currency.EUR)


def test_allocate_never_loses_a_franc():
    parts = xof(1000).allocate([1, 1, 1])
    assert [p.amount_minor for p in parts] == [334, 333, 333]
    assert sum(p.amount_minor for p in parts) == 1000


@given(
    amount=st.integers(min_value=-(10**9), max_value=10**9),
    weights=st.lists(st.integers(min_value=0, max_value=10**6), min_size=1, max_size=20),
)
def test_allocation_parts_always_sum_to_the_whole(amount, weights):
    parts = xof(amount).allocate(weights)
    assert sum(p.amount_minor for p in parts) == amount
    assert len(parts) == len(weights)


def test_eur_to_xof_uses_the_fixed_parity():
    rate = ExchangeRate.fixed(Currency.EUR, Currency.XOF)
    assert rate.convert(Money.of("10", "EUR")) == xof(6560)  # 6559.57 -> 6560
    back = ExchangeRate.fixed(Currency.XOF, Currency.EUR).convert(xof(655957))
    assert back == Money.of("1000", "EUR")


def test_times_and_str():
    assert xof(333).times(3) == xof(999)
    assert Money(2287, Currency.EUR).divided_by(2) == Money(1144, Currency.EUR)  # 1143.5 -> 1144 (even)
    assert str(Money(2287, Currency.EUR)) == "22.87 EUR"
    assert Money.of(Decimal("15000"), Currency.XOF).as_dict() == {"amount": 15000, "currency": "XOF"}
