from decimal import Decimal

import pytest
from gnango_kernel.markets import (
    SUPPORTED_COUNTRIES,
    UEMOA_COUNTRIES,
    InvalidCountry,
    Market,
    country_profile,
    default_tax_rate,
)
from gnango_kernel.money import Currency


@pytest.mark.parametrize("code", ["BJ", "NE", "GW", "CI", "SN"])
def test_every_waemu_member_is_an_xof_spi_market(code):
    p = country_profile(code)
    assert (p.market, p.currencies, p.payout_provider) == (Market.UEMOA, (Currency.XOF,), "spi")


@pytest.mark.parametrize(
    ("code", "vat"), [("SN", "18.00"), ("NE", "19.00"), ("FR", "20.00"), ("DE", "19.00"), ("CM", "19.25")]
)
def test_a_country_starts_with_its_standard_vat(code, vat):
    assert default_tax_rate(code) == Decimal(vat)


def test_countries_without_a_national_vat_start_at_zero_and_default_to_dollars():
    p = country_profile("us")
    assert (p.code, p.market, p.currency, p.tax_rate, p.payout_provider) == (
        "US",
        Market.REST_OF_WORLD,
        Currency.USD,
        Decimal("0.00"),
        "stripe",
    )


def test_the_picker_offers_every_uemoa_country_and_rejects_garbage():
    assert set(SUPPORTED_COUNTRIES) >= UEMOA_COUNTRIES
    assert list(SUPPORTED_COUNTRIES) == sorted(SUPPORTED_COUNTRIES)
    with pytest.raises(InvalidCountry):
        country_profile("France")
