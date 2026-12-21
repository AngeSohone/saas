"""Shop (tenant) aggregate with its members, and invitations."""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Any
from urllib.parse import urlparse
from uuid import UUID

from gnango_kernel.errors import AlreadyExists, DomainError, NotFound, PermissionDenied
from gnango_kernel.events import AggregateRoot
from gnango_kernel.ids import new_id
from gnango_kernel.markets import (
    Market,
    allowed_currencies,
    default_currency,
    default_tax_rate,
    market_for_country,
    normalise_country,
)
from gnango_kernel.money import Currency
from gnango_kernel.permissions import Role
from gnango_kernel.product_types import clean_product_types

from account.domain.events import MemberAdded, MemberInvited, MemberUpdated, ShopCreated, ShopUpdated
from account.domain.slug import check_slug, slugify

SUPPORTED_LANGUAGES = ("fr", "en")
SHOP_ROLES = (Role.OWNER, Role.VENDOR)


class ShopMustHaveAnOwner(DomainError):
    code = "SHOP_MUST_HAVE_AN_OWNER"


class CurrencyNotAllowed(DomainError):
    code = "CURRENCY_NOT_ALLOWED_IN_MARKET"


class InvitationInvalid(DomainError):
    code = "INVITATION_INVALID"


def _product_types(values: list[str] | None) -> list[str]:
    try:
        return clean_product_types(values)
    except ValueError as exc:
        raise DomainError(str(exc), code="INVALID_PRODUCT_TYPE") from exc


def _clean_name(name: str) -> str:
    cleaned = " ".join((name or "").split())
    if not 1 <= len(cleaned) <= 120:
        raise DomainError("shop name must be 1-120 characters", code="INVALID_SHOP_NAME")
    return cleaned


def _clean_email(email: str) -> str:
    cleaned = (email or "").strip().lower()
    if "@" not in cleaned or len(cleaned) > 254:
        raise DomainError("invalid email address", code="INVALID_EMAIL")
    return cleaned


def _check_role(role: Role) -> Role:
    if role not in SHOP_ROLES:
        raise DomainError(f"role must be one of {[r.value for r in SHOP_ROLES]}", code="INVALID_ROLE")
    return role


@dataclass
class Member:
    user_id: UUID
    email: str
    role: Role
    active: bool = True


MAX_DELIVERY_AMOUNT = 100_000_000  # minor units: far above any real fee, below any overflow


@dataclass(eq=False)
class Shop(AggregateRoot):
    id: UUID
    name: str
    country: str
    currency: Currency
    tax_rate: Decimal
    slug: str = ""  # the shop's subdomain (`<slug>.example.com`), unique across the platform
    logo: str | None = None  # address of the logo image (uploaded by the owner), shown on the public pages
    # how the owner is paid directly, without a Gnango account: {"paypal": ..., "bank": {holder, ...}}
    manual_payments: dict[str, Any] = field(default_factory=dict)
    siret: str | None = None  # French company number (14 digits), shown to customers on receipts
    languages: list[str] = field(default_factory=lambda: ["fr", "en"])
    return_window_days: int = 7
    # delivery of online orders, in minor units of the shop currency: the fee, and the order amount from
    # which delivery is free (None: never free)
    delivery_fee: int = 0
    free_delivery_from: int | None = None
    express_fee: int | None = None  # None: express delivery is not offered
    # what the shop sells (chosen by the admin who opened it): the catalogue gets a category per type
    product_types: list[str] = field(default_factory=list)
    members: list[Member] = field(default_factory=list)
    version: int = 1

    @property
    def market(self) -> Market:
        return market_for_country(self.country)

    # -- creation -------------------------------------------------------------
    @classmethod
    def create(
        cls,
        *,
        name: str,
        country: str,
        owner_id: UUID,
        owner_email: str,
        currency: Currency | None = None,
        slug: str | None = None,
    ) -> Shop:
        country = normalise_country(country)
        market = market_for_country(country)
        currency = currency or default_currency(market)
        cls._check_currency(market, currency)
        shop = cls(
            id=new_id(),
            name=_clean_name(name),
            country=country,
            currency=currency,
            tax_rate=default_tax_rate(country),
            slug=check_slug(slug or slugify(name)),
            languages=["fr", "en"] if market is Market.UEMOA else ["en", "fr"],
            members=[Member(owner_id, _clean_email(owner_email), Role.OWNER)],
        )
        shop.record(
            ShopCreated(
                shop_id=shop.id,
                aggregate_id=shop.id,
                name=shop.name,
                slug=shop.slug,
                country=country,
                market=market,
                currency=currency,
                tax_rate=shop.tax_rate,
                owner_user_id=owner_id,
            )
        )
        shop.record(
            MemberAdded(
                shop_id=shop.id,
                aggregate_id=shop.id,
                user_id=owner_id,
                email=shop.members[0].email,
                role=Role.OWNER,
            )
        )
        return shop

    @classmethod
    def open_for_owner(
        cls,
        *,
        name: str,
        country: str,
        currency: Currency | None = None,
        slug: str | None = None,
        product_types: list[str] | None = None,
    ) -> Shop:
        """A shop created by a platform admin: no member yet, its owner joins through an invitation."""
        country = normalise_country(country)
        market = market_for_country(country)
        currency = currency or default_currency(market)
        cls._check_currency(market, currency)
        shop = cls(
            id=new_id(),
            name=_clean_name(name),
            country=country,
            currency=currency,
            tax_rate=default_tax_rate(country),
            slug=check_slug(slug or slugify(name)),
            languages=["fr", "en"] if market is Market.UEMOA else ["en", "fr"],
            product_types=_product_types(product_types),
        )
        shop.record(
            ShopCreated(
                shop_id=shop.id,
                aggregate_id=shop.id,
                name=shop.name,
                slug=shop.slug,
                country=country,
                market=market,
                currency=currency,
                tax_rate=shop.tax_rate,
                product_types=list(shop.product_types),
                languages=list(shop.languages),
            )
        )
        return shop

    @staticmethod
    def _check_currency(market: Market, currency: Currency) -> None:
        if currency not in allowed_currencies(market):
            raise CurrencyNotAllowed(
                f"{currency} is not available for {market} shops; "
                f"use {[c.value for c in allowed_currencies(market)]}"
            )

    # -- profile --------------------------------------------------------------
    def republish(self) -> None:
        """Announce the shop as it is (account.shop.updated.v1): new consumers build their projections."""
        self.update_profile()

    def connect_paypal(self, merchant_id: str | None) -> None:
        """The owner connected (or disconnected) their PayPal business account: payments to it are then
        confirmed by PayPal itself. Announced with the profile."""
        manual = dict(self.manual_payments)
        if merchant_id:
            if not merchant_id.isalnum() or not 8 <= len(merchant_id) <= 20:
                raise DomainError("invalid PayPal merchant id", code="INVALID_PAYPAL")
            manual["paypal_merchant_id"] = merchant_id.upper()
        else:
            manual.pop("paypal_merchant_id", None)
        self.manual_payments = manual
        self.update_profile()

    def set_product_types(self, values: list[str]) -> None:
        """What the shop sells: announced with the profile, so the catalogue adds the missing categories."""
        self.product_types = _product_types(values)
        self.update_profile()

    def update_profile(
        self,
        *,
        name: str | None = None,
        slug: str | None = None,
        currency: Currency | None = None,
        tax_rate: Decimal | None = None,
        languages: list[str] | None = None,
        return_window_days: int | None = None,
        delivery_fee: int | None = None,
        free_delivery_from: int | None = None,
        clear_free_delivery: bool = False,
        express_fee: int | None = None,
        clear_express: bool = False,
        logo: str | None = None,
        clear_logo: bool = False,
        paypal: str | None = None,
        clear_paypal: bool = False,
        bank: dict[str, Any] | None = None,
        clear_bank: bool = False,
        siret: str | None = None,
    ) -> None:
        if siret is not None:
            self.siret = check_siret(siret) if siret.strip() else None  # empty: remove
        manual = dict(self.manual_payments)
        if clear_paypal:
            manual.pop("paypal", None)
        elif paypal is not None:
            manual["paypal"] = check_paypal(paypal)
        if clear_bank:
            manual.pop("bank", None)
        elif bank is not None:
            manual["bank"] = check_bank(**bank)
        self.manual_payments = manual
        if clear_logo:
            self.logo = None
        elif logo is not None:
            if not 8 <= len(logo) <= 512 or (
                not logo.startswith("https://") and not logo.startswith("http://")
            ):
                raise DomainError("the logo must be the address of an uploaded image", code="INVALID_LOGO")
            self.logo = logo
        if name is not None:
            self.name = _clean_name(name)
        if slug is not None:
            self.slug = check_slug(slug)
        if currency is not None:
            self._check_currency(self.market, currency)
            self.currency = currency
        if tax_rate is not None:
            if not Decimal(0) <= tax_rate <= Decimal(100):
                raise DomainError("tax rate must be between 0 and 100", code="INVALID_TAX_RATE")
            self.tax_rate = tax_rate.quantize(Decimal("0.01"))
        if languages is not None:
            if not languages or any(lang not in SUPPORTED_LANGUAGES for lang in languages):
                raise DomainError(
                    f"languages must be a non-empty subset of {SUPPORTED_LANGUAGES}", code="INVALID_LANGUAGES"
                )
            self.languages = list(dict.fromkeys(languages))
        if return_window_days is not None:
            if not 0 <= return_window_days <= 90:
                raise DomainError("return window must be 0-90 days", code="INVALID_RETURN_WINDOW")
            self.return_window_days = return_window_days
        if delivery_fee is not None:
            if not 0 <= delivery_fee <= MAX_DELIVERY_AMOUNT:
                raise DomainError("delivery fee out of range", code="INVALID_DELIVERY_FEE")
            self.delivery_fee = delivery_fee
        if clear_free_delivery:
            self.free_delivery_from = None
        elif free_delivery_from is not None:
            if not 0 < free_delivery_from <= MAX_DELIVERY_AMOUNT:
                raise DomainError("free delivery threshold out of range", code="INVALID_DELIVERY_FEE")
            self.free_delivery_from = free_delivery_from
        if clear_express:
            self.express_fee = None
        elif express_fee is not None:
            if not 0 < express_fee <= MAX_DELIVERY_AMOUNT:
                raise DomainError("express delivery fee out of range", code="INVALID_DELIVERY_FEE")
            self.express_fee = express_fee
        self.record(
            ShopUpdated(
                shop_id=self.id,
                aggregate_id=self.id,
                aggregate_version=self.version + 1,
                name=self.name,
                slug=self.slug,
                currency=self.currency,
                tax_rate=self.tax_rate,
                languages=self.languages,
                return_window_days=self.return_window_days,
                delivery_fee=self.delivery_fee,
                free_delivery_from=self.free_delivery_from,
                express_fee=self.express_fee,
                country=self.country,
                market=self.market,
                product_types=list(self.product_types),
                logo=self.logo,
                manual_payments=dict(self.manual_payments),
            )
        )

    # -- members --------------------------------------------------------------
    def member(self, user_id: UUID) -> Member | None:
        return next((m for m in self.members if m.user_id == user_id), None)

    def role_of(self, user_id: UUID) -> Role | None:
        member = self.member(user_id)
        return member.role if member and member.active else None

    def add_member(self, user_id: UUID, email: str, role: Role) -> None:
        _check_role(role)
        existing = self.member(user_id)
        if existing and existing.active:
            raise AlreadyExists("user is already a member of this shop")
        if existing:
            existing.active, existing.role = True, role
        else:
            self.members.append(Member(user_id, _clean_email(email), role))
        self.record(
            MemberAdded(
                shop_id=self.id,
                aggregate_id=self.id,
                aggregate_version=self.version + 1,
                user_id=user_id,
                email=_clean_email(email),
                role=role,
            )
        )

    def change_member(self, user_id: UUID, *, role: Role | None = None, active: bool | None = None) -> None:
        member = self.member(user_id)
        if member is None:
            raise NotFound("member not found")
        if role is not None:
            member.role = _check_role(role)
        if active is not None:
            member.active = active
        if not any(m.active and m.role is Role.OWNER for m in self.members):
            raise ShopMustHaveAnOwner("a shop must keep at least one active owner")
        self.record(
            MemberUpdated(
                shop_id=self.id,
                aggregate_id=self.id,
                aggregate_version=self.version + 1,
                user_id=user_id,
                role=member.role,
                active=member.active,
            )
        )


class InvitationStatus(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REVOKED = "revoked"


@dataclass(eq=False)
class Invitation(AggregateRoot):
    id: UUID
    shop_id: UUID
    email: str
    role: Role
    token: str
    expires_at: datetime
    invited_by: UUID
    status: InvitationStatus = InvitationStatus.PENDING
    accepted_by: UUID | None = None
    version: int = 1

    @classmethod
    def create(
        cls, *, shop: Shop, email: str, role: Role, invited_by: UUID, now: datetime, ttl_days: int
    ) -> Invitation:
        email = _clean_email(email)
        _check_role(role)
        if any(m.email == email and m.active for m in shop.members):
            raise AlreadyExists("this person is already a member of the shop")
        invitation = cls(
            id=new_id(),
            shop_id=shop.id,
            email=email,
            role=role,
            token=secrets.token_urlsafe(32),
            expires_at=now + timedelta(days=ttl_days),
            invited_by=invited_by,
        )
        invitation.record(
            MemberInvited(
                shop_id=shop.id,
                aggregate_id=invitation.id,
                invitation_id=invitation.id,
                email=email,
                role=role,
                accept_token=invitation.token,
                expires_at=invitation.expires_at,
                shop_name=shop.name,
            )
        )
        return invitation

    def accept(self, *, user_id: UUID, email: str, email_verified: bool, now: datetime) -> None:
        if self.status is not InvitationStatus.PENDING:
            raise InvitationInvalid(f"invitation is {self.status}")
        if now > self.expires_at:
            raise InvitationInvalid("invitation has expired")
        if not email_verified or _clean_email(email) != self.email:
            raise PermissionDenied("sign in with the verified account the invitation was sent to")
        self.status = InvitationStatus.ACCEPTED
        self.accepted_by = user_id

    def revoke(self) -> None:
        if self.status is not InvitationStatus.PENDING:
            raise InvitationInvalid(f"invitation is {self.status}")
        self.status = InvitationStatus.REVOKED


def check_siret(value: str) -> str:
    """A French SIRET: 14 digits (spaces allowed) that pass the Luhn check (La Poste's SIREN 356000000 has
    its own rule: the digit sum is a multiple of 5)."""
    digits = re.sub(r"[\s.]", "", value)
    if not re.fullmatch(r"\d{14}", digits):
        raise DomainError("a SIRET has 14 digits", code="INVALID_SIRET")
    total = sum(
        (d * 2 - 9 if d * 2 > 9 else d * 2) if i % 2 == 0 else d for i, d in enumerate(map(int, digits))
    )
    valid = sum(map(int, digits)) % 5 == 0 if digits.startswith("356000000") else total % 10 == 0
    if not valid:
        raise DomainError("this SIRET is not valid: check the digits", code="INVALID_SIRET")
    return digits


# --- manual payment details (PayPal, bank account) -------------------------------------------------------
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,200}\.[A-Za-z]{2,}$")
_PAYPAL_HOSTS = frozenset({"paypal.me", "www.paypal.me", "paypal.com", "www.paypal.com"})


def check_paypal(value: str) -> str:
    """A PayPal.me link or the PayPal account's email: where customers send the money."""
    value = value.strip()
    if _EMAIL.match(value):
        return value.lower()
    parsed = urlparse(value)
    if parsed.scheme == "https" and parsed.hostname in _PAYPAL_HOSTS and len(value) <= 200:
        return value
    raise DomainError("give a PayPal.me link or your PayPal email", code="INVALID_PAYPAL")


def _iban_ok(compact: str) -> bool:
    rearranged = compact[4:] + compact[:4]
    digits = "".join(str(int(c, 36)) for c in rearranged)
    return int(digits) % 97 == 1


def check_bank(
    *, holder: str, account: str, bic: str | None = None, name: str | None = None
) -> dict[str, str]:
    """The shop's bank account: holder, IBAN (checked) or local account number (RIB), optional BIC."""
    holder = " ".join(holder.split())
    if not 2 <= len(holder) <= 80:
        raise DomainError("the account holder's name is required", code="INVALID_BANK_HOLDER")
    compact = re.sub(r"[\s-]", "", account).upper()
    if not re.fullmatch(r"[A-Z0-9]{8,34}", compact):
        raise DomainError(
            "the account number must have 8 to 34 letters and digits", code="INVALID_BANK_ACCOUNT"
        )
    if re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", compact) and not _iban_ok(compact):
        raise DomainError("this IBAN is not valid: check its digits", code="INVALID_IBAN")
    out = {"holder": holder, "account": compact}
    if bic and bic.strip():
        code = bic.strip().upper()
        if not re.fullmatch(r"[A-Z0-9]{8}([A-Z0-9]{3})?", code):
            raise DomainError("the BIC has 8 or 11 characters", code="INVALID_BIC")
        out["bic"] = code
    if name and name.strip():
        out["name"] = " ".join(name.split())[:80]
    return out
