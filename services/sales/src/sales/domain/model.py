"""Sales: the customer book, orders (online and in the shop), payments and sales with their receipts.

An order records where it came from (channel, campaign) and who bought (customer snapshot: name, phone,
social account). Online orders wait for their stock (inventory holds it), then for the payment; a paid
order always becomes a sale with a numbered receipt. Sales in the shop are paid at once.
"""

from __future__ import annotations

import secrets
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid5

from gnango_kernel.errors import DomainError, NotFound, PermissionDenied
from gnango_kernel.events import AggregateRoot
from gnango_kernel.ids import new_id
from gnango_kernel.markets import Market
from gnango_kernel.money import Currency, Money

from sales.domain.events import (
    CustomerChanged,
    OrderCancelled,
    OrderHoldExtended,
    OrderOutOfStock,
    OrderPaid,
    OrderPlaced,
    OrderShipped,
    PaymentConfirmed,
    SaleCompleted,
)

PAYMENT_WINDOW = timedelta(minutes=20)  # an online order not paid in time gives its units back
PAY_ON_DELIVERY_WINDOW = timedelta(hours=24)  # the units stay held until the courier delivers and is paid
PAY_ON_DELIVERY_COUNTRIES = frozenset({"CI"})  # shops that offer payment on delivery (extend as markets ask)
MAX_LINES = 50
MAX_QUANTITY = 999
NAME_MAX, HANDLE_MAX, NOTES_MAX = 120, 200, 2000


class Channel(StrEnum):
    """Where the order came from."""

    STORE = "store"  # in the shop
    FACEBOOK = "facebook"
    INSTAGRAM = "instagram"
    WHATSAPP = "whatsapp"
    TIKTOK = "tiktok"
    WEB = "web"  # the payment link shared elsewhere (SMS, website…)
    OTHER = "other"


SOCIAL_CHANNELS = frozenset({Channel.FACEBOOK, Channel.INSTAGRAM, Channel.WHATSAPP, Channel.TIKTOK})


class PaymentMethod(StrEnum):
    SPI = "spi"  # BCEAO instant payment (UEMOA), online
    CARD = "card"  # Stripe, online (Europe, rest of the world)
    CASH = "cash"  # in the shop
    MOBILE_MONEY = "mobile_money"  # received directly by the shop (Wave, Orange Money…), in the shop
    PAYPAL = "paypal"  # the customer pays the owner's PayPal; the owner confirms when it arrived
    BANK_TRANSFER = "bank_transfer"  # the customer pays the owner's bank account; the owner confirms
    PAYPAL_CHECKOUT = "paypal_checkout"  # the owner connected PayPal: PayPal confirms by webhook, online


ONLINE_METHODS = frozenset({PaymentMethod.SPI, PaymentMethod.CARD, PaymentMethod.PAYPAL_CHECKOUT})
SHOP_METHODS = frozenset({PaymentMethod.CASH, PaymentMethod.MOBILE_MONEY})
#: money goes straight to the owner, outside Gnango: nothing confirms it but the owner
MANUAL_METHODS = frozenset({PaymentMethod.PAYPAL, PaymentMethod.BANK_TRANSFER})
MANUAL_HOLD = timedelta(hours=48)  # the units wait this long for a transfer, once the customer chose it


def manual_checkout(
    details: dict[str, Any], method: PaymentMethod, order: Order, shop_name: str, page_url: str
) -> tuple[str, str | None]:
    """(link, QR content) of a manual payment."""
    total = order.total
    if method is PaymentMethod.PAYPAL:
        target = str(details.get("paypal") or "")
        if target.startswith("https://"):
            # paypal.me/<name>/<amount><CUR> opens PayPal with the amount filled in
            amount = f"{total.to_decimal():.{total.currency.exponent}f}"
            if total.currency.value in {"EUR", "USD"}:
                return f"{target.rstrip('/')}/{amount}{total.currency.value}", None
            return target, None
        return page_url, None  # an email has no link: the page shows it
    bank = details.get("bank") or {}
    account = str(bank.get("account") or "")
    if total.currency.value == "EUR" and account[:2].isalpha() and len(account) >= 15:
        epc = "\n".join(
            [
                "BCD", "002", "1", "SCT", str(bank.get("bic") or ""), str(bank.get("holder") or "")[:70],
                account, f"EUR{total.to_decimal():.2f}", "", order.number[:35], "",
            ]
        )  # fmt: skip
        return page_url, epc
    return page_url, None


def online_methods(market: Market | None) -> list[PaymentMethod]:
    """ADR-0010: SPI in the UEMOA, card (Stripe) elsewhere. A UEMOA shop whose card payouts are approved
    offers the card as well (customers abroad, or who prefer it); the shop's features still decide."""
    if market is None:
        return []
    return [PaymentMethod.SPI, PaymentMethod.CARD] if market is Market.UEMOA else [PaymentMethod.CARD]


#: the account feature that says the shop's payouts for a method are approved
PAYOUT_FEATURES: dict[PaymentMethod, str] = {
    PaymentMethod.SPI: "payments.spi",
    PaymentMethod.CARD: "payments.stripe",
}


class InvalidOrderState(DomainError):
    code = "INVALID_ORDER_STATE"


class InvalidPaymentState(DomainError):
    code = "INVALID_PAYMENT_STATE"


class InsufficientStock(DomainError):
    """Units not held for the order and not free either: the sale is not recorded (the stock never goes
    below zero). `shortages`: variant_id, requested, available."""

    code = "INSUFFICIENT_STOCK"

    def __init__(self, shortages: list[dict[str, Any]]) -> None:
        first = shortages[0]
        super().__init__(
            f"only {first['available']} in stock, {first['requested']} asked"
            if len(shortages) == 1
            else f"{len(shortages)} articles are short of stock",
            **first,
            articles_short=len(shortages),
        )
        self.shortages = shortages


# --- projections from other services ---------------------------------------------------------------------
def vat_included(amount: Money, rate: Decimal) -> Money:
    """The VAT inside a tax-inclusive amount (prices are shown with VAT): amount x rate / (100 + rate)."""
    if not rate or amount.amount_minor <= 0:
        return Money.zero(amount.currency)
    part = Decimal(amount.amount_minor) * rate / (Decimal(100) + rate)
    return Money(int(part.quantize(Decimal(1), rounding=ROUND_HALF_UP)), amount.currency)


class DeliveryOption(StrEnum):
    STANDARD = "standard"
    EXPRESS = "express"  # faster, charged its own fee


@dataclass
class ShopProfile:
    shop_id: UUID
    name: str = ""
    currency: Currency | None = None
    country: str | None = None
    market: Market | None = None
    # from account.subscription.changed.v1: a payment feature is granted only when the plan includes it AND a
    # platform admin has checked the shop's payout account (SPI merchant id / Stripe account)
    features: frozenset[str] = frozenset()
    blocked: bool = False  # suspended, or expired when the event was sent
    plan_ends_at: datetime | None = None  # the plan also ends by itself, without any event
    subscription_version: int = 0
    stripe_account_id: str | None = None  # the connected account checkouts are created on (acct_…)
    spi_merchant_id: str | None = None  # the shop's beneficiary identifier at the SPI participant
    # from account.shop.updated.v1, minor units of the shop currency
    delivery_fee: int = 0
    free_delivery_from: int | None = None  # order amount from which delivery is free
    express_fee: int | None = None  # None: express delivery is not offered
    tax_rate: Decimal = Decimal(0)  # standard VAT (%) of the shop, from account.shop.*.v1; prices include it
    logo: str | None = None  # the shop's logo address, from account.shop.*.v1
    slug: str | None = None  # the shop's subdomain (`<slug>.example.com`), from account.shop.*.v1
    # how the owner is paid directly, from account.shop.*.v1: {"paypal": ..., "bank": {holder, account, ...}}
    manual_payments: dict[str, Any] = field(default_factory=dict)

    def collects_email(self) -> bool:
        """Europe: the customer gives an email, and gets the order's emails (received, shipped)."""
        return self.market is Market.EUROPE

    def offers_pay_on_delivery(self) -> bool:
        return (self.country or "") in PAY_ON_DELIVERY_COUNTRIES

    def offers_express(self) -> bool:
        return bool(self.express_fee) and self.currency is not None

    def delivery_fee_for(
        self, subtotal: Money, option: DeliveryOption = DeliveryOption.STANDARD
    ) -> Money | None:
        """The delivery fee of an order, computed here and never taken from the client (None: no fee)."""
        if self.currency is None or subtotal.currency != self.currency:
            return None
        if option is DeliveryOption.EXPRESS:
            if not self.express_fee:
                raise DomainError("this shop does not offer express delivery", code="EXPRESS_UNAVAILABLE")
            return Money(self.express_fee, self.currency)  # express is never free
        if not self.delivery_fee:
            return None
        if self.free_delivery_from is not None and subtotal.amount_minor >= self.free_delivery_from:
            return None
        return Money(self.delivery_fee, self.currency)

    @property
    def paypal_merchant_id(self) -> str | None:
        """The owner's connected PayPal business account (through Gnango), if any."""
        return str(self.manual_payments.get("paypal_merchant_id") or "") or None

    def paypal_checkout_open(self, now: datetime) -> bool:
        """Connected PayPal, shop live, and a currency PayPal handles (it has no CFA franc)."""
        if self.blocked or (self.plan_ends_at is not None and now >= self.plan_ends_at):
            return False
        return bool(self.paypal_merchant_id) and self.currency in {Currency.EUR, Currency.USD}

    def manual_methods(self, now: datetime) -> list[PaymentMethod]:
        """PayPal and bank transfer, once the owner gave the details (their own money: no approval)."""
        if self.blocked or (self.plan_ends_at is not None and now >= self.plan_ends_at):
            return []
        found = []
        if self.manual_payments.get("paypal"):
            found.append(PaymentMethod.PAYPAL)
        if (self.manual_payments.get("bank") or {}).get("account"):
            found.append(PaymentMethod.BANK_TRANSFER)
        return found

    def online_methods(self, now: datetime) -> list[PaymentMethod]:
        """The methods a customer may pay this shop with online: none until its payouts are approved, so no
        money is ever taken for a shop that has no checked account to receive it."""
        if self.blocked or (self.plan_ends_at is not None and now >= self.plan_ends_at):
            return []
        return [m for m in online_methods(self.market) if PAYOUT_FEATURES[m] in self.features]


@dataclass(frozen=True)
class VariantInfo:
    sku: str
    attributes: dict[str, str]
    prices: tuple[Money, ...]
    title: str | None = None  # chosen by the shop; shown to the customer instead of the attributes

    def price(self, currency: Currency | None) -> Money | None:
        return next((p for p in self.prices if p.currency == currency), None)

    def label(self) -> str:
        return self.title or " / ".join(v for v in self.attributes.values() if v)


@dataclass(frozen=True)
class Promo:
    """A running sale on a product: Soldes d'hiver, Black Friday…"""

    percent: int
    label: str | None = None
    ends_at: datetime | None = None

    def apply(self, price: Money) -> Money:
        cut = Decimal(price.amount_minor) * (100 - self.percent) / 100
        return Money(int(cut.quantize(Decimal(1), rounding=ROUND_HALF_EVEN)), price.currency)


@dataclass
class CategoryRef:
    """A category of the shop's catalogue (from catalog.category.upserted.v1): a name and its parent."""

    category_id: UUID
    shop_id: UUID
    name: str
    parent_id: UUID | None = None
    version: int = 0


@dataclass
class ProductRef:
    """What the payment page shows, from catalog events."""

    product_id: UUID
    shop_id: UUID
    name: str
    description: str | None = None
    brand: str | None = None
    images: list[str] = field(default_factory=list)
    video: str | None = None  # the product's clip (15 s at most), shown on the storefront
    active: bool = True
    published: bool = True  # shown in the public catalogue (the payment link works either way)
    variants: dict[UUID, VariantInfo] = field(default_factory=dict)
    version: int = 0
    tax_rate: Decimal | None = None  # the product's own VAT (%); None: the shop's rate applies
    category_id: UUID | None = None
    discount: dict[str, Any] | None = None  # the sale: {percent, label, starts_at, ends_at}

    def sale(self, now: datetime) -> Promo | None:
        """The sale running now (percentage, name, end), if any; outside its dates there is none."""
        d = self.discount
        if not d:
            return None
        starts, ends = d.get("starts_at"), d.get("ends_at")
        if starts and now < datetime.fromisoformat(starts):
            return None
        if ends and now >= datetime.fromisoformat(ends):
            return None
        return Promo(int(d["percent"]), d.get("label"), datetime.fromisoformat(ends) if ends else None)

    def price_at(self, variant_id: UUID, currency: Currency | None, now: datetime) -> Money | None:
        """The price a customer pays now: the catalogue price less the running sale."""
        variant = self.variants.get(variant_id)
        base = variant.price(currency) if variant else None
        sale = self.sale(now)
        return base if base is None or sale is None else sale.apply(base)

    def title(self, variant_id: UUID) -> str:
        variant = self.variants.get(variant_id)
        suffix = variant.label() if variant else ""
        return f"{self.name} ({suffix})" if suffix and len(self.variants) > 1 else self.name


# --- the customer book -----------------------------------------------------------------------------------
def clean_handle(value: str | None) -> str | None:
    """`@awa.k ` -> `awa.k`; empty -> None."""
    text = (value or "").strip()
    if text.startswith("@"):
        text = text[1:]
    return text[:HANDLE_MAX] or None


def _clean_socials(socials: Mapping[str, str | None]) -> dict[str, str]:
    out: dict[str, str] = {}
    for channel, handle in socials.items():
        if Channel(channel) not in SOCIAL_CHANNELS:
            raise DomainError(f"{channel} is not a social network", code="INVALID_SOCIAL_CHANNEL")
        if cleaned := clean_handle(handle):
            out[Channel(channel).value] = cleaned
    return out


class WhatsAppConsent(StrEnum):
    """Whether the customer agreed to receive the shop's news on WhatsApp (Meta requires an explicit opt-in
    before any marketing message, and the customer must be able to stop at any time)."""

    UNKNOWN = "unknown"  # never asked: no marketing message
    REQUESTED = "requested"  # the opt-in message (approved by Meta) was sent; waiting for the answer
    GRANTED = "granted"
    DECLINED = "declined"  # answered no: never asked again
    WITHDRAWN = "withdrawn"  # was granted, then stopped (STOP): never messaged again


class ConsentSource(StrEnum):
    SHOP = "shop"  # the owner or a seller recorded that the customer agreed (in person, by phone)
    CHECKOUT = "checkout"  # ticked on the payment page
    REPLY = "reply"  # answered the opt-in message on WhatsApp


@dataclass(eq=False)
class Customer(AggregateRoot):
    """A shop's customer, known by phone number (E.164), with their social accounts."""

    id: UUID
    shop_id: UUID
    phone: str
    name: str
    created_at: datetime
    email: str | None = None
    country: str | None = None  # ISO 3166-1 alpha-2, as given by the payer's card or wallet
    city: str | None = None
    socials: dict[str, str] = field(default_factory=dict)  # channel -> account (@handle, page, number)
    whatsapp_consent: WhatsAppConsent = WhatsAppConsent.UNKNOWN
    whatsapp_consent_at: datetime | None = None
    whatsapp_consent_source: ConsentSource | None = None
    notes: str | None = None
    orders_count: int = 0
    total_spent: Money | None = None
    first_purchase_at: datetime | None = None
    last_purchase_at: datetime | None = None
    version: int = 1

    @property
    def person_id(self) -> UUID:
        """The same person across shops: each shop keeps its own customer record (its own notes, history and
        contact details), and this key, derived from the E.164 phone number, lets the platform's
        administrators see that two records are one person. Shops never see it."""
        return uuid5(PERSON_NAMESPACE, self.phone)

    @classmethod
    def create(
        cls,
        *,
        shop_id: UUID,
        phone: str,
        name: str,
        now: datetime,
        email: str | None = None,
        socials: Mapping[str, str | None] | None = None,
        notes: str | None = None,
    ) -> Customer:
        customer = cls(new_id(), shop_id, phone, "", now)
        customer._set(name=name, email=email, socials=socials or {}, notes=notes)
        customer._changed()
        return customer

    def _set(
        self, *, name: str, email: str | None, socials: Mapping[str, str | None], notes: str | None
    ) -> None:
        name = (name or "").strip()
        if not 1 <= len(name) <= NAME_MAX:
            raise DomainError("the customer needs a name (1 to 120 characters)", code="INVALID_NAME")
        email = (email or "").strip() or None
        if email and ("@" not in email or len(email) > 200):
            raise DomainError("invalid email address", code="INVALID_EMAIL")
        self.name, self.email = name, email.lower() if email else None
        self.socials = _clean_socials(socials)
        self.notes = (notes or "").strip()[:NOTES_MAX] or None

    def update(
        self, *, name: str, email: str | None, socials: Mapping[str, str | None], notes: str | None
    ) -> None:
        self._set(name=name, email=email, socials=socials, notes=notes)
        self._changed()

    def learn(self, *, name: str, channel: Channel, handle: str | None) -> bool:
        """An order tells us more: a name if we had none, the social account it came from."""
        changed = False
        if name.strip() and not self.name:
            self.name, changed = name.strip()[:NAME_MAX], True
        handle = clean_handle(handle)
        if handle and channel in SOCIAL_CHANNELS and self.socials.get(channel.value) != handle:
            self.socials = {**self.socials, channel.value: handle}
            changed = True
        if changed:
            self._changed()
        return changed

    def learn_payer(self, payer: PayerInfo, *, email_taken: bool = False) -> bool:
        """The payment tells us who paid (card details, SPI wallet): fills what we do not know yet and never
        overwrites what the shop or the customer typed. An email already held by another customer is not
        taken (one customer, one email)."""
        changed = False
        if payer.name and not self.name:
            self.name, changed = payer.name[:NAME_MAX], True
        if payer.email and not self.email and not email_taken:
            self.email, changed = payer.email, True
        if payer.country and not self.country:
            self.country, changed = payer.country, True
        if payer.city and not self.city:
            self.city, changed = payer.city, True
        if changed:
            self._changed()
        return changed

    # --- WhatsApp consent -------------------------------------------------------------------------------
    @property
    def can_receive_whatsapp_marketing(self) -> bool:
        return self.whatsapp_consent is WhatsAppConsent.GRANTED

    def can_be_asked_for_whatsapp(self) -> bool:
        """Only once, and never after a refusal or a STOP."""
        return self.whatsapp_consent in (WhatsAppConsent.UNKNOWN, WhatsAppConsent.REQUESTED)

    def request_whatsapp_consent(self, at: datetime) -> None:
        if not self.can_be_asked_for_whatsapp():
            raise DomainError(
                "this customer cannot be asked again",
                code="CONSENT_NOT_ASKABLE",
                state=self.whatsapp_consent.value,
            )
        self.whatsapp_consent, self.whatsapp_consent_at = WhatsAppConsent.REQUESTED, at
        self.whatsapp_consent_source = None
        self._changed()

    def agree_whatsapp(self, source: ConsentSource, at: datetime) -> bool:
        """Yes: ticked on the payment page, answered on WhatsApp, or recorded by the shop. A customer who
        stopped or declined is only brought back by their own act (checkout or reply), not by a shop."""
        if self.whatsapp_consent is WhatsAppConsent.GRANTED:
            return False
        if source is ConsentSource.SHOP and self.whatsapp_consent in (
            WhatsAppConsent.DECLINED,
            WhatsAppConsent.WITHDRAWN,
        ):
            raise DomainError(
                "the customer refused or stopped: they must opt in themselves", code="CONSENT_REFUSED"
            )
        self.whatsapp_consent, self.whatsapp_consent_at, self.whatsapp_consent_source = (
            WhatsAppConsent.GRANTED,
            at,
            source,
        )
        self._changed()
        return True

    def refuse_whatsapp(self, at: datetime, *, stop: bool = False) -> bool:
        """No (to the opt-in message) or STOP (any time): recorded, so nobody asks or messages them again."""
        target = (
            WhatsAppConsent.WITHDRAWN
            if (stop or self.can_receive_whatsapp_marketing)
            else WhatsAppConsent.DECLINED
        )
        if self.whatsapp_consent in (WhatsAppConsent.WITHDRAWN, target):
            return False
        self.whatsapp_consent, self.whatsapp_consent_at, self.whatsapp_consent_source = (
            target,
            at,
            ConsentSource.REPLY,
        )
        self._changed()
        return True

    def record_purchase(self, total: Money, at: datetime) -> None:
        self.orders_count += 1
        same = self.total_spent is not None and self.total_spent.currency == total.currency
        self.total_spent = self.total_spent + total if same and self.total_spent else total
        self.first_purchase_at = self.first_purchase_at or at
        self.last_purchase_at = at

    def _changed(self) -> None:
        self.record(
            CustomerChanged(
                shop_id=self.shop_id,
                aggregate_id=self.id,
                aggregate_version=self.version + 1,
                phone=self.phone,
                name=self.name,
                socials=dict(self.socials),
            )
        )


# --- orders ----------------------------------------------------------------------------------------------
class OrderStatus(StrEnum):
    PLACED = "placed"  # online: waiting for inventory to hold the units
    AWAITING_PAYMENT = "awaiting_payment"  # units held until expires_at
    PAID = "paid"  # a sale with its receipt
    OUT_OF_STOCK = "out_of_stock"  # inventory refused: nothing held, nothing to pay
    CANCELLED = "cancelled"
    EXPIRED = "expired"  # not paid in time


OPEN_STATUSES = frozenset({OrderStatus.PLACED, OrderStatus.AWAITING_PAYMENT})


@dataclass(frozen=True)
class OrderLine:
    variant_id: UUID
    product_id: UUID | None
    label: str
    quantity: int
    unit_price: Money
    tax_rate: Decimal = Decimal(0)  # VAT (%) included in the price, as it was when the order was placed
    image: str | None = None  # the product's first photo when the order was placed (thumbnail)

    @property
    def total(self) -> Money:
        return self.unit_price.times(self.quantity)

    @property
    def tax(self) -> Money:
        return vat_included(self.total, self.tax_rate)

    def as_event(self) -> dict[str, Any]:
        return {"variant_id": str(self.variant_id), "quantity": self.quantity}


@dataclass(frozen=True)
class Buyer:
    """Who ordered, as they were at the time (the customer book may change later)."""

    customer_id: UUID
    name: str
    phone: str
    social_handle: str | None = None  # their account on the order's channel
    email: str | None = None  # where the order's emails go (Europe)


LANGUAGES = frozenset({"fr", "en"})


def clean_email(raw: str | None) -> str | None:
    """A usable address, lowercased; empty -> None."""
    value = (raw or "").strip().lower()
    if not value:
        return None
    local, _, domain = value.partition("@")
    if not local or "." not in domain or len(value) > 200 or " " in value:
        raise DomainError("invalid email address", code="INVALID_EMAIL")
    return value


def public_token() -> str:
    """Unguessable: order status and receipt pages are public to whoever has the link."""
    return secrets.token_urlsafe(18)


def _check_lines(lines: list[OrderLine], currency: Currency) -> None:
    if not 1 <= len(lines) <= MAX_LINES:
        raise DomainError("an order has 1 to 50 lines", code="LINES_REQUIRED")
    for line in lines:
        if not 1 <= line.quantity <= MAX_QUANTITY:
            raise DomainError("quantities go from 1 to 999", code="INVALID_QUANTITY")
        if line.unit_price.currency != currency or line.unit_price.is_negative():
            raise DomainError("every line is priced in the shop currency", code="INVALID_PRICE")
    if len({line.variant_id for line in lines}) != len(lines):
        raise DomainError("one line per product", code="DUPLICATE_LINE")


@dataclass(frozen=True)
class DeliveryAddress:
    """Where to deliver an order: a street or district, the city, and a landmark (many addresses have no
    number: "near the market, blue gate")."""

    line: str
    city: str
    country: str | None = None  # ISO 3166-1 alpha-2
    landmark: str | None = None

    @classmethod
    def of(
        cls, *, line: str, city: str, country: str | None = None, landmark: str | None = None
    ) -> DeliveryAddress:
        line, city = (line or "").strip(), (city or "").strip()
        if not (3 <= len(line) <= 200) or not (1 <= len(city) <= 120):
            raise DomainError(
                "give the delivery address (3 to 200 characters) and the city", code="INVALID_ADDRESS"
            )
        code = (country or "").strip().upper() or None
        if code is not None and not (len(code) == 2 and code.isalpha()):
            raise DomainError("the country is a two-letter code", code="INVALID_ADDRESS")
        return cls(line, city, code, (landmark or "").strip()[:200] or None)

    def as_dict(self) -> dict[str, str | None]:
        return {"line": self.line, "city": self.city, "country": self.country, "landmark": self.landmark}


PERSON_NAMESPACE = UUID("6f1d3a52-6c0e-4d8b-9a37-2b0d1c9e5a10")


@dataclass(frozen=True)
class PayerInfo:
    """What the payment provider says about who paid, cleaned: every field optional."""

    name: str | None = None
    email: str | None = None
    phone: str | None = None
    country: str | None = None
    city: str | None = None

    @classmethod
    def clean(cls, *, name: Any = None, email: Any = None, phone: Any = None, country: Any = None,
              city: Any = None) -> PayerInfo:  # fmt: skip
        def text(value: Any, limit: int) -> str | None:
            return str(value).strip()[:limit] or None if isinstance(value, str) else None

        mail = text(email, 200)
        code = text(country, 2)
        return cls(
            name=text(name, NAME_MAX),
            email=mail.lower() if mail and "@" in mail else None,
            phone=text(phone, 30),
            country=code.upper() if code and len(code) == 2 and code.isalpha() else None,
            city=text(city, 120),
        )

    def known(self) -> bool:
        return any((self.name, self.email, self.country, self.city))


@dataclass(eq=False)
class Order(AggregateRoot):
    id: UUID
    shop_id: UUID
    number: str  # C-000042, per shop
    channel: Channel
    buyer: Buyer
    lines: list[OrderLine]
    currency: Currency
    created_at: datetime
    status: OrderStatus = OrderStatus.PLACED
    token: str = field(default_factory=public_token)
    expires_at: datetime | None = None
    campaign_id: UUID | None = None
    created_by: UUID | None = None  # the vendor, for sales in the shop
    note: str | None = None
    paid_at: datetime | None = None
    closed_reason: str | None = None
    shortages: list[dict[str, Any]] = field(default_factory=list)
    delivery: DeliveryAddress | None = None
    delivery_fee: Money | None = None  # charged on top of the lines; None: delivery is free or not charged
    delivery_option: DeliveryOption = DeliveryOption.STANDARD
    delivery_tax_rate: Decimal = Decimal(0)  # VAT (%) included in the delivery fee
    pay_on_delivery: bool = False  # the customer pays the courier (SPI) when the order arrives
    courier_token: str | None = None  # the courier's link: customer contact, address, amount to collect
    courier_phone: str | None = None  # E.164: where the courier is paid (SPI), set before the link is given
    courier_fee: int | None = None  # minor units: what the shop pays the courier once the customer has paid
    courier_settled_at: datetime | None = None  # the shop paid the courier
    language: str = "fr"  # the customer's language: their emails are written in it
    carrier: str | None = None  # who delivers (Colissimo, DHL…), once the order is handed over
    tracking_code: str | None = None
    tracking_url: str | None = None
    shipped_at: datetime | None = None
    delivered_at: datetime | None = None  # the courier handed the order over (and, for cash, took the money)
    review_invited_at: datetime | None = (
        None  # the invitation to review the products was handled (sent or skipped)
    )
    version: int = 1
    hold_ended_at: datetime | None = None  # inventory let the held units go (the deadline passed)

    @property
    def tax(self) -> Money:
        """The VAT included in `total` (prices and delivery fee are tax-inclusive)."""
        total = Money.zero(self.currency)
        for line in self.lines:
            total = total + line.tax
        return total + vat_included(self.delivery_fee, self.delivery_tax_rate) if self.delivery_fee else total

    @property
    def subtotal(self) -> Money:
        total = Money.zero(self.currency)
        for line in self.lines:
            total = total + line.total
        return total

    @property
    def total(self) -> Money:
        return self.subtotal + self.delivery_fee if self.delivery_fee else self.subtotal

    @property
    def units(self) -> int:
        return sum(line.quantity for line in self.lines)

    @classmethod
    def place(
        cls,
        *,
        shop_id: UUID,
        number: str,
        channel: Channel,
        buyer: Buyer,
        lines: list[OrderLine],
        currency: Currency,
        now: datetime,
        campaign_id: UUID | None = None,
        window: timedelta = PAYMENT_WINDOW,
        created_by: UUID | None = None,
        note: str | None = None,
        delivery: DeliveryAddress | None = None,
        delivery_fee: Money | None = None,
        delivery_option: DeliveryOption = DeliveryOption.STANDARD,
        delivery_tax_rate: Decimal = Decimal(0),
        pay_on_delivery: bool = False,
        courier_phone: str | None = None,
        courier_fee: int | None = None,
        language: str = "fr",
    ) -> Order:
        """An online order (payment page): inventory is asked to hold the units. Paid on delivery: the hold
        lasts a day and a courier link is made."""
        _check_lines(lines, currency)
        if pay_on_delivery:
            if delivery is None:
                raise DomainError("payment on delivery needs a delivery address", code="DELIVERY_REQUIRED")
            window = PAY_ON_DELIVERY_WINDOW
        order = cls(
            new_id(), shop_id, number, channel, buyer, list(lines), currency, now,
            expires_at=now + window, campaign_id=campaign_id,
            created_by=created_by, note=(note or "").strip()[:500] or None, delivery=delivery,
            delivery_fee=delivery_fee, delivery_option=delivery_option, delivery_tax_rate=delivery_tax_rate,
            pay_on_delivery=pay_on_delivery, courier_token=public_token() if pay_on_delivery else None,
            language=language if language in LANGUAGES else "fr",
        )  # fmt: skip
        if courier_phone is not None and courier_fee is not None:
            order.assign_courier(courier_phone, courier_fee)
        order.record(
            OrderPlaced(
                shop_id=shop_id,
                aggregate_id=order.id,
                number=number,
                channel=channel.value,
                expires_at=order.expires_at.isoformat() if order.expires_at else "",
                lines=[line.as_event() for line in lines],
            )
        )
        return order

    @classmethod
    def in_shop(
        cls,
        *,
        shop_id: UUID,
        number: str,
        channel: Channel,
        buyer: Buyer,
        lines: list[OrderLine],
        currency: Currency,
        now: datetime,
        vendor_id: UUID,
        note: str | None = None,
    ) -> Order:
        """Recorded by a vendor and paid at once (cash, mobile money received by the shop)."""
        _check_lines(lines, currency)
        order = cls(
            new_id(), shop_id, number, channel, buyer, list(lines), currency, now,
            created_by=vendor_id, note=(note or "").strip()[:500] or None,
        )  # fmt: skip
        order.mark_paid(now)
        return order

    def stock_held(self, expires_at: datetime) -> None:
        if self.status is OrderStatus.PLACED:
            self.status = OrderStatus.AWAITING_PAYMENT
            self.expires_at = min(self.expires_at or expires_at, expires_at)

    def hold_ended(self, at: datetime) -> None:
        """Inventory let the held units go: a payment arriving now must find them still free in the stock."""
        if self.status in OPEN_STATUSES and self.hold_ended_at is None:
            self.hold_ended_at = at

    @property
    def stock_is_held(self) -> bool:
        """The units are held by inventory for this order: paying it takes them out whatever else happened."""
        return self.status is OrderStatus.AWAITING_PAYMENT and self.hold_ended_at is None

    def stock_refused(self, shortages: list[dict[str, Any]]) -> None:
        if self.status is OrderStatus.PLACED:
            self.status, self.shortages, self.closed_reason = (
                OrderStatus.OUT_OF_STOCK,
                shortages,
                "out_of_stock",
            )

    def extend_hold(self, until: datetime) -> bool:
        """The customer pays by transfer: the units wait longer. True when the deadline moved."""
        if self.status is not OrderStatus.AWAITING_PAYMENT or (self.expires_at and self.expires_at >= until):
            return False
        self.expires_at = until
        self.record(
            OrderHoldExtended(
                shop_id=self.shop_id,
                aggregate_id=self.id,
                aggregate_version=self.version + 1,
                expires_at=until.isoformat(),
            )
        )
        return True

    def can_pay(self, now: datetime) -> bool:
        return self.status is OrderStatus.AWAITING_PAYMENT and not self.is_overdue(now)

    def is_overdue(self, now: datetime) -> bool:
        return self.status in OPEN_STATUSES and self.expires_at is not None and now >= self.expires_at

    def mark_paid(self, now: datetime) -> None:
        """Money received. A paid order always becomes a sale, even if it expired or was cancelled in the
        meantime (the customer paid: the owner sees it and decides, e.g. a refund)."""
        if self.status is OrderStatus.PAID:
            raise InvalidOrderState("the order is already paid")
        if self.status is OrderStatus.OUT_OF_STOCK:
            raise InvalidOrderState("the order was refused: out of stock")
        self.status, self.paid_at, self.closed_reason = OrderStatus.PAID, now, None
        self.record(
            OrderPaid(
                shop_id=self.shop_id,
                aggregate_id=self.id,
                aggregate_version=self.version + 1,
                number=self.number,
                channel=self.channel.value,
                customer_id=self.buyer.customer_id,
                total=self.total,
                lines=[line.as_event() for line in self.lines],
            )
        )

    def paid_out_of_stock(self, shortages: list[dict[str, Any]], now: datetime) -> None:
        """Money received but the units are no longer there (the hold had ended and the stock was sold
        meanwhile): no sale is recorded, the stock never goes below zero, and the owner refunds."""
        if self.status is OrderStatus.PAID:
            raise InvalidOrderState("the order is already paid")
        self.status, self.paid_at, self.shortages, self.closed_reason = (
            OrderStatus.OUT_OF_STOCK,
            now,
            shortages,
            "paid_out_of_stock",
        )
        self.record(
            OrderOutOfStock(
                shop_id=self.shop_id,
                aggregate_id=self.id,
                aggregate_version=self.version + 1,
                number=self.number,
                customer_id=self.buyer.customer_id,
                total=self.total,
                shortages=shortages,
            )
        )

    def assign_courier(self, phone: str, fee: int) -> None:
        """Who delivers and what they are paid, before the courier's link exists."""
        if not self.pay_on_delivery:
            raise DomainError("only an order paid on delivery has a courier", code="COURIER_NOT_APPLICABLE")
        if self.status not in OPEN_STATUSES:
            raise InvalidOrderState(f"a {self.status} order has no courier to change")
        if not 0 <= fee <= self.total.amount_minor:
            raise DomainError(
                "the courier's amount cannot exceed the order total", code="INVALID_COURIER_FEE"
            )
        self.courier_phone, self.courier_fee = phone, fee

    def ship(self, carrier: str, tracking_code: str, tracking_url: str | None, now: datetime) -> bool:
        """The shop gave the carrier's tracking code (the customer is emailed). Returns False when nothing
        changed, so a second click does not send the same email again."""
        if self.status is not OrderStatus.PAID:
            raise InvalidOrderState("only a paid order can be shipped")
        if self.delivery is None:
            raise DomainError("this order is not delivered", code="NOT_DELIVERED")
        carrier, code = carrier.strip()[:60], tracking_code.strip()[:80]
        url = (tracking_url or "").strip() or None
        if not carrier or not code:
            raise DomainError("give the carrier and the tracking code", code="TRACKING_REQUIRED")
        if url and (not url.startswith("https://") or len(url) > 300 or " " in url):
            raise DomainError("the tracking link must be an https address", code="INVALID_TRACKING_URL")
        if (carrier, code, url) == (self.carrier, self.tracking_code, self.tracking_url):
            return False
        self.carrier, self.tracking_code, self.tracking_url = carrier, code, url
        self.shipped_at = now
        self.record(
            OrderShipped(
                shop_id=self.shop_id,
                aggregate_id=self.id,
                aggregate_version=self.version + 1,
                number=self.number,
                carrier=carrier,
                tracking_code=code,
                tracking_url=url,
            )
        )
        return True

    def deliver(self, now: datetime) -> bool:
        """The courier handed the order over. Only a paid order is delivered (cash is recorded as a payment
        first). Returns False when it was already marked, so a second tap changes nothing."""
        if not self.pay_on_delivery:
            raise DomainError("only an order paid on delivery has a courier", code="COURIER_NOT_APPLICABLE")
        if self.status is not OrderStatus.PAID:
            raise InvalidOrderState("the order must be paid before it is delivered")
        if self.delivered_at is not None:
            return False
        self.delivered_at = now
        return True

    def courier_link_ready(self) -> bool:
        return bool(self.courier_token and self.courier_phone and self.courier_fee is not None)

    def settle_courier(self, now: datetime) -> None:
        """The shop paid the courier (the customer's payment must have arrived)."""
        if self.status is not OrderStatus.PAID:
            raise InvalidOrderState("the courier is paid once the customer has paid")
        if self.courier_fee is None or self.courier_phone is None:
            raise DomainError("this order has no courier amount", code="COURIER_NOT_APPLICABLE")
        if self.courier_settled_at is not None:
            raise InvalidOrderState("the courier was already paid")
        self.courier_settled_at = now

    def cancel(self, reason: str = "cancelled") -> None:
        if self.status not in OPEN_STATUSES:
            raise InvalidOrderState(f"a {self.status} order cannot be cancelled")
        self._close(OrderStatus.CANCELLED, reason)

    def expire(self, now: datetime) -> None:
        if not self.is_overdue(now):
            raise InvalidOrderState("the order is not overdue")
        self._close(OrderStatus.EXPIRED, "expired")

    def _close(self, status: OrderStatus, reason: str) -> None:
        self.status, self.closed_reason = status, reason[:200]
        self.record(
            OrderCancelled(
                shop_id=self.shop_id,
                aggregate_id=self.id,
                aggregate_version=self.version + 1,
                number=self.number,
                reason=self.closed_reason,
                lines=[line.as_event() for line in self.lines],
            )
        )


# --- payments --------------------------------------------------------------------------------------------
class PaymentStatus(StrEnum):
    PENDING = "pending"  # the customer is at the provider (SPI, card)
    CONFIRMED = "confirmed"
    FAILED = "failed"


@dataclass(eq=False)
class Payment(AggregateRoot):
    id: UUID
    shop_id: UUID
    order_id: UUID
    method: PaymentMethod
    amount: Money
    created_at: datetime
    status: PaymentStatus = PaymentStatus.PENDING
    provider_ref: str | None = None
    checkout_url: str | None = None
    qr_payload: str | None = None  # what the payment QR code encodes, when the provider gives one (SPI)
    confirmed_at: datetime | None = None
    failure_reason: str | None = None
    version: int = 1

    @classmethod
    def online(cls, *, order: Order, method: PaymentMethod, now: datetime) -> Payment:
        if method not in ONLINE_METHODS:
            raise DomainError("choose an online payment method", code="INVALID_PAYMENT_METHOD")
        return cls(new_id(), order.shop_id, order.id, method, order.total, now)

    @classmethod
    def manual(
        cls, *, order: Order, method: PaymentMethod, now: datetime, shop: ShopProfile, page_url: str
    ) -> Payment:
        """The customer will pay the owner directly (PayPal, bank): pending until the owner confirms.
        Like any payment it has a link and a QR code: the PayPal.me link with the amount, the SEPA transfer
        QR (EPC) of a euro IBAN, else the order page that shows the details."""
        if method not in MANUAL_METHODS:
            raise DomainError("choose PayPal or bank transfer", code="INVALID_PAYMENT_METHOD")
        payment = cls(new_id(), order.shop_id, order.id, method, order.total, now)
        link, qr = manual_checkout(shop.manual_payments, method, order, shop.name, page_url)
        payment.started(order.number, link, qr)  # the reference the customer writes on their payment
        return payment

    @classmethod
    def in_shop(cls, *, order: Order, method: PaymentMethod, now: datetime) -> Payment:
        if method not in SHOP_METHODS:
            raise DomainError("choose cash or mobile money", code="INVALID_PAYMENT_METHOD")
        payment = cls(new_id(), order.shop_id, order.id, method, order.total, now)
        payment.confirm(now)
        return payment

    def started(self, provider_ref: str, checkout_url: str, qr_payload: str | None = None) -> None:
        self.provider_ref, self.checkout_url = provider_ref[:100], checkout_url[:500]
        self.qr_payload = qr_payload[:1000] if qr_payload else None

    def confirm(self, now: datetime) -> None:
        if self.status is not PaymentStatus.PENDING:
            raise InvalidPaymentState(f"the payment is already {self.status}")
        self.status, self.confirmed_at = PaymentStatus.CONFIRMED, now
        self.record(
            PaymentConfirmed(
                shop_id=self.shop_id,
                aggregate_id=self.id,
                aggregate_version=self.version + 1,
                order_id=self.order_id,
                method=self.method.value,
                amount=self.amount,
            )
        )

    def fail(self, reason: str) -> None:
        if self.status is not PaymentStatus.PENDING:
            raise InvalidPaymentState(f"the payment is already {self.status}")
        self.status, self.failure_reason = PaymentStatus.FAILED, reason[:200]


# --- sales and receipts ----------------------------------------------------------------------------------
@dataclass(eq=False)
class Sale(AggregateRoot):
    """A paid order and its receipt: numbered per shop and year (2026-000042), shareable by link."""

    id: UUID
    shop_id: UUID
    order_id: UUID
    order_number: str
    receipt_number: str
    channel: Channel
    buyer: Buyer
    lines: list[OrderLine]
    total: Money
    payment_method: PaymentMethod
    paid_at: datetime
    campaign_id: UUID | None = None
    sold_by: UUID | None = None
    token: str = field(default_factory=public_token)
    delivery_fee: Money | None = None  # included in `total`, shown on the receipt
    delivery_option: DeliveryOption = DeliveryOption.STANDARD
    delivery_tax_rate: Decimal = Decimal(0)
    version: int = 1

    @property
    def tax(self) -> Money:
        """The VAT included in `total`."""
        total = Money.zero(self.total.currency)
        for line in self.lines:
            total = total + line.tax
        return total + vat_included(self.delivery_fee, self.delivery_tax_rate) if self.delivery_fee else total

    @classmethod
    def of(cls, order: Order, payment: Payment, receipt_number: str) -> Sale:
        if order.status is not OrderStatus.PAID or order.paid_at is None:
            raise InvalidOrderState("only a paid order makes a sale")
        sale = cls(
            new_id(), order.shop_id, order.id, order.number, receipt_number, order.channel, order.buyer,
            list(order.lines), order.total, payment.method, order.paid_at,
            campaign_id=order.campaign_id, sold_by=order.created_by, delivery_fee=order.delivery_fee,
            delivery_option=order.delivery_option, delivery_tax_rate=order.delivery_tax_rate,
        )  # fmt: skip
        sale.record(
            SaleCompleted(
                shop_id=sale.shop_id,
                aggregate_id=sale.id,
                order_id=order.id,
                receipt_number=receipt_number,
                channel=order.channel.value,
                customer_id=order.buyer.customer_id,
                campaign_id=order.campaign_id,
                payment_method=payment.method.value,
                total=sale.total,
                lines=[
                    {
                        "variant_id": str(x.variant_id),
                        "product_id": str(x.product_id) if x.product_id else None,
                        "quantity": x.quantity,
                        "unit_price": x.unit_price.as_dict(),
                    }
                    for x in order.lines
                ],
            )
        )
        return sale


def order_number(n: int) -> str:
    return f"C-{n:06d}"


def receipt_number(year: int, n: int) -> str:
    return f"{year}-{n:06d}"


# --- reviews ---------------------------------------------------------------------------------------------
MAX_COMMENT = 1000


def public_name(name: str) -> str:
    """`Awa Kouassi` -> `Awa K.`: a review shows the first name and the initial of the last one."""
    parts = name.split()
    if not parts:
        return "—"
    return parts[0][:30] if len(parts) == 1 else f"{parts[0][:30]} {parts[-1][0].upper()}."


class FeatureNotInPlan(PermissionDenied):
    """The shop's plan does not include this option (the analysis is part of the Business plan)."""

    code = "PLAN_FEATURE_REQUIRED"


ANALYTICS_FEATURE = "analytics"


class ExpenseCategory(StrEnum):
    RENT = "rent"
    SALARIES = "salaries"
    TRANSPORT = "transport"
    MARKETING = "marketing"
    UTILITIES = "utilities"  # electricity, water, internet, phone
    TAXES = "taxes"
    OTHER = "other"


@dataclass
class Expense:
    """A charge of the shop (rent, salaries, transport…), entered by the owner: the "charges" of the monthly
    analysis. Supplies are not entered here: they come from the stock."""

    id: UUID
    shop_id: UUID
    spent_on: date
    category: ExpenseCategory
    label: str
    amount: Money
    created_by: UUID | None = None

    @classmethod
    def record(
        cls,
        *,
        shop_id: UUID,
        spent_on: date,
        category: ExpenseCategory,
        label: str,
        amount: Money,
        by: UUID,
    ) -> Expense:
        clean = (label or "").strip()[:120]
        if amount.amount_minor <= 0:
            raise DomainError("the amount of a charge must be positive", code="INVALID_EXPENSE")
        return cls(new_id(), shop_id, spent_on, category, clean or category.value, amount, by)


@dataclass
class Review:
    """What a customer who paid thinks of a product, or of the shop itself (`product_id` is then the
    shop's id): one per order and subject (they may edit it)."""

    id: UUID
    shop_id: UUID
    product_id: UUID
    order_id: UUID
    author: str
    rating: int
    comment: str | None
    created_at: datetime
    hidden: bool = False  # the shop owner removed it from the public page

    @classmethod
    def write(
        cls, *, order: Order, product_id: UUID, rating: int, comment: str | None, now: datetime
    ) -> Review:
        if order.status is not OrderStatus.PAID:
            raise DomainError("only a paid order can be reviewed", code="ORDER_NOT_PAID")
        if product_id != order.shop_id and all(line.product_id != product_id for line in order.lines):
            raise NotFound("this product is not in the order")
        text = _check_review(rating, comment)
        return cls(
            id=new_id(),
            shop_id=order.shop_id,
            product_id=product_id,
            order_id=order.id,
            author=public_name(order.buyer.name),
            rating=rating,
            comment=text,
            created_at=now,
        )

    @property
    def is_shop_review(self) -> bool:
        return self.product_id == self.shop_id

    def edit(self, rating: int, comment: str | None) -> None:
        self.comment = _check_review(rating, comment)
        self.rating = rating


def _check_review(rating: int, comment: str | None) -> str | None:
    if not 1 <= rating <= 5:
        raise DomainError("the rating is from 1 to 5", code="INVALID_RATING")
    text = (comment or "").strip() or None
    if text and len(text) > MAX_COMMENT:
        raise DomainError(f"the comment is at most {MAX_COMMENT} characters", code="COMMENT_TOO_LONG")
    return text


@dataclass(frozen=True)
class ReviewSummary:
    count: int
    average: float | None  # 1 to 5, one decimal
