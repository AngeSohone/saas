"""Markets decide currencies and payment methods (ADR-0010)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from gnango_kernel.errors import DomainError
from gnango_kernel.money import Currency


class Market(StrEnum):
    UEMOA = "uemoa"
    EUROPE = "europe"
    REST_OF_WORLD = "rest_of_world"


# The eight WAEMU members: all use the XOF and BCEAO's instant payment system (SPI).
UEMOA_COUNTRIES = frozenset({"BJ", "BF", "CI", "GW", "ML", "NE", "SN", "TG"})
EUROPE_COUNTRIES = frozenset(
    {
        "AT",
        "BE",
        "BG",
        "HR",
        "CY",
        "CZ",
        "DK",
        "EE",
        "FI",
        "FR",
        "DE",
        "GR",
        "HU",
        "IE",
        "IT",
        "LV",
        "LT",
        "LU",
        "MT",
        "NL",
        "PL",
        "PT",
        "RO",
        "SK",
        "SI",
        "ES",
        "SE",
        "IS",
        "LI",
        "NO",
        "CH",
        "GB",
        "MC",
        "AD",
        "SM",
    }
)


# Rest of the world offered in country pickers (West/Central Africa, Maghreb, North America).
OTHER_COUNTRIES = frozenset(
    {"CM", "GA", "CG", "CD", "TD", "CF", "GQ", "GN", "GH", "NG", "GM", "SL", "LR", "MR", "CV"}
    | {"MA", "TN", "DZ", "US", "CA"}
)
SUPPORTED_COUNTRIES = tuple(sorted(UEMOA_COUNTRIES | EUROPE_COUNTRIES | OTHER_COUNTRIES))

# Standard VAT rate (%) a new shop starts with; the owner can change it in the shop settings.
# Countries without a single national rate (US sales tax, …) start at 0. Review when rates change.
STANDARD_VAT: dict[str, Decimal] = {
    code: Decimal(rate)
    for code, rate in {
        # UEMOA
        "BJ": "18", "BF": "18", "CI": "18", "GW": "19", "ML": "18", "NE": "19", "SN": "18", "TG": "18",
        # Europe
        "AT": "20", "BE": "21", "BG": "20", "HR": "25", "CY": "19", "CZ": "21", "DK": "25", "EE": "24",
        "FI": "25.5", "FR": "20", "DE": "19", "GR": "24", "HU": "27", "IE": "23", "IT": "22", "LV": "21",
        "LT": "21", "LU": "17", "MT": "18", "NL": "21", "PL": "23", "PT": "23", "RO": "21", "SK": "23",
        "SI": "22", "ES": "21", "SE": "25", "IS": "24", "LI": "8.1", "NO": "25", "CH": "8.1", "GB": "20",
        "MC": "20", "AD": "4.5",
        # Rest of the world
        "CM": "19.25", "GA": "18", "CG": "18.9", "CD": "16", "TD": "18", "GN": "18", "MA": "20",
        "TN": "19", "DZ": "19", "NG": "7.5", "MR": "16", "CV": "15", "CA": "5",
    }.items()
}  # fmt: skip


class InvalidCountry(DomainError):
    code = "INVALID_COUNTRY"


def normalise_country(country: str) -> str:
    code = (country or "").strip().upper()
    if len(code) != 2 or not code.isalpha():
        raise InvalidCountry(f"country must be an ISO 3166-1 alpha-2 code, got {country!r}")
    return code


def market_for_country(country: str) -> Market:
    code = normalise_country(country)
    if code in UEMOA_COUNTRIES:
        return Market.UEMOA
    if code in EUROPE_COUNTRIES:
        return Market.EUROPE
    return Market.REST_OF_WORLD


def allowed_currencies(market: Market) -> tuple[Currency, ...]:
    if market is Market.UEMOA:
        return (Currency.XOF,)
    if market is Market.EUROPE:
        return (Currency.EUR, Currency.USD)
    return (Currency.USD, Currency.EUR)


def default_currency(market: Market) -> Currency:
    return allowed_currencies(market)[0]


def default_tax_rate(country: str) -> Decimal:
    """The country's standard VAT, 0 when it has no single national rate (the owner then sets it)."""
    return STANDARD_VAT.get(normalise_country(country), Decimal("0")).quantize(Decimal("0.01"))


@dataclass(frozen=True)
class CountryProfile:
    """What a shop opened in this country starts with: market, currencies, VAT, payout provider."""

    code: str
    market: Market
    currencies: tuple[Currency, ...]
    tax_rate: Decimal

    @property
    def currency(self) -> Currency:
        return self.currencies[0]

    @property
    def payout_provider(self) -> str:
        return "spi" if self.market is Market.UEMOA else "stripe"


def country_profile(country: str) -> CountryProfile:
    code = normalise_country(country)
    market = market_for_country(code)
    return CountryProfile(code, market, allowed_currencies(market), default_tax_rate(code))
