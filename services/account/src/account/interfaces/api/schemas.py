from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from gnango_kernel.markets import CountryProfile, Market
from gnango_kernel.money import Currency
from gnango_kernel.permissions import Role
from gnango_web.schemas import MoneyModel
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from account.domain.billing import PaymentMethod, PaymentStatus, SubscriptionPayment
from account.domain.integrations import IntegrationEnvironment, IntegrationKind, PlatformIntegration, Provider
from account.domain.model import Invitation, Shop
from account.domain.subscriptions import (
    PLANS,
    Feature,
    Plan,
    PlanSpec,
    Status,
    Subscription,
    SuspensionReason,
)


class ShopCreateIn(BaseModel):
    model_config = ConfigDict(json_schema_extra={"example": {"name": "Boutique Awa", "country": "SN"}})

    name: str = Field(min_length=1, max_length=120)
    country: str = Field(
        min_length=2, max_length=2, description="ISO 3166-1 alpha-2, e.g. SN, CI, ML, BF, TG, FR"
    )
    currency: Currency | None = Field(default=None, description="Defaults from the market (XOF in UEMOA)")


class BankIn(BaseModel):
    holder: str = Field(min_length=2, max_length=80, description="Name of the account holder")
    account: str = Field(min_length=8, max_length=50, description="IBAN (checked) or local account number")
    bic: str | None = Field(default=None, max_length=11)
    name: str | None = Field(default=None, max_length=80, description="Name of the bank")


class BankOut(BaseModel):
    holder: str
    account: str
    bic: str | None = None
    name: str | None = None


class ShopPatchIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    slug: str | None = Field(
        default=None,
        min_length=3,
        max_length=40,
        description="The shop's subdomain (`<slug>.example.com`): 3 to 40 lowercase letters, digits, "
        "hyphens. "
        "Changing it breaks links already shared",
    )
    currency: Currency | None = None
    tax_rate: Decimal | None = Field(default=None, ge=0, le=100)
    languages: list[str] | None = None
    return_window_days: int | None = Field(default=None, ge=0, le=90)
    delivery_fee: int | None = Field(
        default=None, ge=0, le=100_000_000, description="Minor units of the shop currency (XOF: francs)"
    )
    free_delivery_from: int | None = Field(
        default=None, gt=0, le=100_000_000, description="Order amount from which delivery is free"
    )
    clear_free_delivery: bool = Field(default=False, description="true: delivery is never free")
    express_fee: int | None = Field(
        default=None, gt=0, le=100_000_000, description="Express delivery fee, minor units; never free"
    )
    clear_express: bool = Field(default=False, description="true: express delivery is not offered")
    logo: str | None = Field(
        default=None,
        min_length=8,
        max_length=512,
        description="Address of the logo, from `POST /products/photos` of the catalogue API",
    )
    clear_logo: bool = Field(default=False, description="true: remove the logo")
    paypal: str | None = Field(
        default=None, max_length=200, description="PayPal.me link or PayPal email: customers may pay there"
    )
    clear_paypal: bool = Field(default=False, description="true: stop offering PayPal")
    bank: BankIn | None = Field(default=None, description="Bank account: customers may pay by transfer")
    clear_bank: bool = Field(default=False, description="true: stop offering bank transfer")
    siret: str | None = Field(
        default=None, max_length=20, description="French SIRET (14 digits); empty text removes it"
    )


class MemberOut(BaseModel):
    user_id: UUID
    email: str
    role: Role
    active: bool


class ShopOut(BaseModel):
    id: UUID
    name: str
    slug: str = Field(description="The shop's subdomain: `<slug>.<shop domain>` opens its catalogue")
    country: str
    market: Market
    currency: Currency
    tax_rate: Decimal
    languages: list[str]
    return_window_days: int
    delivery_fee: int = Field(description="Minor units of the shop currency")
    free_delivery_from: int | None = Field(description="Order amount from which delivery is free")
    express_fee: int | None = Field(description="Express delivery fee, minor units; null: not offered")
    product_types: list[str] = Field(description="What the shop sells (chosen when an admin opened it)")
    logo: str | None = Field(default=None, description="Address of the shop's logo")
    paypal: str | None = Field(default=None, description="PayPal.me link or email customers can pay")
    paypal_connected: bool = Field(
        default=False, description="PayPal account connected: payments confirmed by PayPal"
    )
    bank: BankOut | None = Field(default=None, description="Bank account customers can pay by transfer")
    siret: str | None = Field(default=None, description="The shop's SIRET, 14 digits")
    version: int

    @classmethod
    def of(cls, shop: Shop) -> ShopOut:
        return cls(
            id=shop.id,
            name=shop.name,
            slug=shop.slug,
            country=shop.country,
            market=shop.market,
            currency=shop.currency,
            tax_rate=shop.tax_rate,
            languages=shop.languages,
            return_window_days=shop.return_window_days,
            delivery_fee=shop.delivery_fee,
            free_delivery_from=shop.free_delivery_from,
            express_fee=shop.express_fee,
            product_types=shop.product_types,
            logo=shop.logo,
            siret=shop.siret,
            paypal=shop.manual_payments.get("paypal"),
            paypal_connected=bool(shop.manual_payments.get("paypal_merchant_id")),
            bank=BankOut(**shop.manual_payments["bank"]) if shop.manual_payments.get("bank") else None,
            version=shop.version,
        )


class MembershipOut(BaseModel):
    shop_id: UUID
    name: str
    role: Role
    market: Market
    currency: Currency


class MeOut(BaseModel):
    user_id: UUID
    email: str | None
    name: str | None
    is_admin: bool
    shops: list[MembershipOut]


class MemberPatchIn(BaseModel):
    role: Role | None = None
    active: bool | None = None


class InvitationIn(BaseModel):
    email: EmailStr
    role: Role = Role.VENDOR


class InvitationOut(BaseModel):
    id: UUID
    email: str
    role: Role
    status: str
    expires_at: datetime
    accept_url: str | None = None
    emailed: bool = False  # the link was also sent to the invitee by email

    @classmethod
    def of(cls, inv: Invitation, accept_url: str | None = None) -> InvitationOut:
        return cls(
            id=inv.id,
            email=inv.email,
            role=inv.role,
            status=inv.status.value,
            expires_at=inv.expires_at,
            accept_url=accept_url,
        )


class AuthzOut(BaseModel):
    user_id: UUID
    shop_id: UUID
    role: Role
    permissions: list[str]
    plan: str = "starter"
    status: str = Field(default="trial", description="trial, active, expired or suspended")
    blocked: bool = Field(False, description="Expired or suspended: members only reach billing")
    features: list[str] = Field(
        default_factory=list, description="Features of the plan, after admin overrides"
    )


class CountryOut(BaseModel):
    """What a shop opened in this country starts with (ADR-0010)."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "code": "SN",
                "market": "uemoa",
                "currency": "XOF",
                "currencies": ["XOF"],
                "tax_rate": "18.00",
                "payout_provider": "spi",
            }
        }
    )

    code: str = Field(description="ISO 3166-1 alpha-2")
    market: Market
    currency: Currency = Field(description="Default currency")
    currencies: list[Currency] = Field(description="Currencies a shop of this country may use")
    tax_rate: Decimal = Field(description="Standard VAT (%) a new shop starts with; 0 when none")
    payout_provider: Literal["spi", "stripe"]

    @classmethod
    def of(cls, p: CountryProfile) -> CountryOut:
        return cls(
            code=p.code,
            market=p.market,
            currency=p.currency,
            currencies=list(p.currencies),
            tax_rate=p.tax_rate,
            payout_provider="spi" if p.payout_provider == "spi" else "stripe",
        )


class ClientConfigOut(BaseModel):
    api_versions: list[str]
    min_supported_app_version: str


class IntegrationFieldOut(BaseModel):
    name: str
    secret: bool
    required: bool
    pattern: str | None = Field(default=None, description="Expected format (regular expression)")
    value: str | None = Field(default=None, description="Current value; always null for secrets")
    is_set: bool
    hint: str | None = Field(default=None, description="Masked secret, e.g. sk_test_…4242")


class IntegrationOut(BaseModel):
    provider: Provider
    kind: IntegrationKind
    markets: list[str]
    environment: IntegrationEnvironment
    enabled: bool
    configured: bool = Field(description="Every required field is set")
    missing: list[str]
    fields: list[IntegrationFieldOut]
    version: int = Field(description="0 when never configured")
    updated_at: datetime | None
    updated_by: UUID | None

    @classmethod
    def of(cls, i: PlatformIntegration) -> IntegrationOut:
        fields = []
        for f in i.spec.fields:
            sealed = i.secrets.get(f.name) if f.secret else None
            value = None if f.secret else i.settings.get(f.name)
            fields.append(
                IntegrationFieldOut(
                    name=f.name,
                    secret=f.secret,
                    required=f.required,
                    pattern=f.pattern,
                    value=value,
                    is_set=bool(sealed or value),
                    hint=sealed.hint if sealed else None,
                )
            )
        return cls(
            provider=i.provider,
            kind=i.spec.kind,
            markets=list(i.spec.markets),
            environment=i.environment,
            enabled=i.enabled,
            configured=not i.missing,
            missing=i.missing,
            fields=fields,
            version=i.version,
            updated_at=i.updated_at,
            updated_by=i.updated_by,
        )


class IntegrationPatchIn(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "environment": "sandbox",
                "settings": {"publishable_key": "pk_test_51Abc..."},
                "secrets": {"secret_key": "sk_test_51Abc...", "webhook_secret": "whsec_..."},
                "enabled": True,
            }
        }
    )

    environment: IntegrationEnvironment | None = None
    enabled: bool | None = None
    settings: dict[str, str | None] = Field(
        default_factory=dict, description="Public values; null clears an optional field"
    )
    secrets: dict[str, str | None] = Field(
        default_factory=dict,
        description="Write-only: omit a secret to keep it, null clears an optional one. Never returned.",
    )


class PaymentAccountsOut(BaseModel):
    spi_enabled: bool
    spi_merchant_id: str | None
    stripe_enabled: bool
    stripe_account_id: str | None
    spi_pending: bool = Field(
        False, description="Entered by the owner, waiting for the owner to confirm the emailed link"
    )
    stripe_pending: bool = False
    submitted_at: datetime | None = None
    provider: Literal["spi", "stripe"] = Field(description="How the shop is paid, by market (ADR-0010)")


class PayoutAccountIn(BaseModel):
    model_config = ConfigDict(json_schema_extra={"example": {"account_id": "MERCH-CI-0042"}})

    account_id: str = Field(min_length=3, max_length=120, description="SPI merchant id, or Stripe acct_…")


class SuspensionOut(BaseModel):
    reason: SuspensionReason
    note: str | None
    since: datetime


class SubscriptionOut(BaseModel):
    plan: Plan
    status: Status
    blocked: bool = Field(description="Expired or suspended: the shop cannot be used until reactivated")
    suspension: SuspensionOut | None = None
    trial_ends_at: datetime | None
    period_start: datetime | None
    period_end: datetime | None
    ends_at: datetime | None
    features: list[Feature] = Field(
        description="Effective features (plan + overrides, payments when enabled)"
    )
    overrides: dict[Feature, bool]
    max_users: int | None
    max_products: int | None
    max_storage_mb: int | None = Field(
        default=None, description="Photos and videos, in MB (empty: unlimited)"
    )
    payments: PaymentAccountsOut
    version: int

    @classmethod
    def of(cls, s: Subscription, now: datetime) -> SubscriptionOut:
        return cls(
            plan=s.plan,
            status=s.status(now),
            blocked=s.blocked(now),
            suspension=SuspensionOut(
                reason=s.suspension.reason, note=s.suspension.note, since=s.suspension.since
            )
            if s.suspension
            else None,
            trial_ends_at=s.trial_ends_at,
            period_start=s.period_start,
            period_end=s.period_end,
            ends_at=s.ends_at(),
            features=sorted(s.features(now)),
            overrides=dict(s.overrides),
            max_users=s.limits.max_users,
            max_products=s.limits.max_products,
            max_storage_mb=s.limits.max_storage_mb,
            payments=PaymentAccountsOut(
                **{k: v for k, v in vars(s.payments).items() if k != "submitted_by"},
                provider=s.payout_provider,
            ),
            version=s.version,
        )


class PlanOut(BaseModel):
    plan: Plan
    features: list[Feature]
    max_users: int | None
    max_products: int | None
    max_storage_mb: int | None = Field(
        default=None, description="Photos and videos, in MB (empty: unlimited)"
    )
    trial_days: int | None = None
    prices: list[MoneyModel] = Field(default_factory=list, description="Monthly price in each currency")


class PlanUpdateIn(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "features": ["social.share", "payments.spi"],
                "max_users": 5,
                "max_products": None,
                "max_storage_mb": 5120,
                "prices": [{"amount": 15000, "currency": "XOF"}],
            }
        }
    )

    features: list[Feature]
    max_users: int | None = Field(default=None, ge=1, description="Empty: unlimited")
    max_products: int | None = Field(default=None, ge=1, description="Empty: unlimited")
    max_storage_mb: int | None = Field(
        default=None, ge=1, description="Photos and videos of each shop, in MB. Empty: unlimited"
    )
    prices: list[MoneyModel] = Field(
        default_factory=list,
        description="Monthly price per currency (minor units): none for the demo, at least one otherwise",
    )


class AdminShopOut(BaseModel):
    id: UUID
    name: str
    slug: str
    country: str
    market: Market
    currency: Currency
    tax_rate: Decimal = Field(description="Shop default VAT (%)")
    owners: list[str] = Field(description="E-mails of the active owners")
    members: int
    pending_owner: str | None = Field(default=None, description="Invited owner who has not joined yet")
    product_types: list[str] = Field(description="What the shop sells")
    subscription: SubscriptionOut | None


class AdminShopCreateIn(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {"name": "Boutique Awa", "country": "SN", "owner_email": "user-test@example.com"}
        }
    )

    name: str = Field(min_length=1, max_length=120)
    country: str = Field(min_length=2, max_length=2)
    owner_email: EmailStr
    currency: Currency | None = None
    trial_days: int = Field(default=30, ge=1, le=365)
    plan: Plan = Plan.BUSINESS  # the plan during the trial: every feature by default
    product_types: list[str] = Field(
        default_factory=list,
        description="What the shop sells: the catalogue gets a category per type, with its variant options",
    )


class AdminShopRenameIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class AdminShopProductTypesIn(BaseModel):
    product_types: list[str] = Field(description="What the shop sells; replaces the list")


class AdminShopCreatedOut(BaseModel):
    shop: AdminShopOut
    invitation_url: str
    emailed: bool = False  # the link was also sent to the owner by email


class PaymentSwitchIn(BaseModel):
    enabled: bool
    account_id: str | None = Field(default=None, description="SPI merchant id, or Stripe acct_…")


class SubscriptionPatchIn(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "plan": "standard",
                "period_start": "2026-12-04T00:00:00Z",
                "period_end": "2027-12-04T00:00:00Z",
                "features": {"social.tiktok": True},
                "spi": {"enabled": True, "account_id": "MERCH-SN-0042"},
            }
        }
    )

    plan: Plan | None = None
    trial_ends_at: datetime | None = Field(default=None, description="End of the Starter demo")
    period_start: datetime | None = None
    period_end: datetime | None = Field(default=None, description="End of the paid period")
    features: dict[Feature, bool | None] = Field(
        default_factory=dict,
        description="true/false overrides the plan for this shop; null restores the plan",
    )
    spi: PaymentSwitchIn | None = None
    stripe: PaymentSwitchIn | None = None


def plan_out(p: PlanSpec) -> PlanOut:
    from account.domain.billing import MONTHLY_PRICES
    from account.domain.subscriptions import TRIAL_DAYS

    return PlanOut(
        plan=p.plan,
        features=sorted(p.features),
        max_users=p.max_users,
        max_products=p.max_products,
        max_storage_mb=p.max_storage_mb,
        trial_days=TRIAL_DAYS if p.plan is Plan.STARTER else None,
        prices=[
            MoneyModel(amount=m.amount_minor, currency=m.currency)
            for m in MONTHLY_PRICES.get(p.plan, {}).values()
        ],
    )


def plan_catalogue() -> list[PlanOut]:
    return [plan_out(p) for p in PLANS.values()]


class PaymentOut(BaseModel):
    id: UUID
    plan: Plan
    months: int
    amount: MoneyModel
    method: PaymentMethod
    status: PaymentStatus
    reference: str | None
    checkout_url: str | None = Field(description="Where the owner pays (pending online payments)")
    created_at: datetime
    paid_at: datetime | None

    @classmethod
    def of(cls, p: SubscriptionPayment) -> PaymentOut:
        return cls(
            id=p.id,
            plan=p.plan,
            months=p.months,
            amount=MoneyModel(amount=p.amount.amount_minor, currency=p.amount.currency),
            method=p.method,
            status=p.status,
            reference=p.reference,
            checkout_url=p.checkout_url if p.status is PaymentStatus.PENDING else None,
            created_at=p.created_at,
            paid_at=p.paid_at,
        )


class PlanPriceOut(BaseModel):
    plan: Plan
    monthly: MoneyModel


class BillingOut(BaseModel):
    subscription: SubscriptionOut
    method: PaymentMethod = Field(description="How this shop pays online: SPI (UEMOA) or Stripe")
    online: bool = Field(description="Online payment is available; otherwise contact Gnango")
    prices: list[PlanPriceOut]
    payments: list[PaymentOut]


class StartPaymentIn(BaseModel):
    model_config = ConfigDict(json_schema_extra={"example": {"plan": "standard", "months": 12}})

    plan: Plan
    months: int = Field(ge=1, le=24)


class SandboxOutcomeIn(BaseModel):
    paid: bool


class SuspendIn(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={"example": {"reason": "non_payment", "note": "Facture de novembre"}}
    )

    reason: SuspensionReason
    note: str | None = Field(default=None, max_length=500)


class RecordPaymentIn(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "example": {"plan": "standard", "months": 12, "method": "mobile_money", "reference": "OM-88213"}
        }
    )

    plan: Plan
    months: int = Field(ge=1, le=24)
    method: PaymentMethod
    amount: MoneyModel | None = Field(default=None, description="Defaults to the plan's price")
    reference: str | None = Field(default=None, max_length=120)


class PortfolioLinkOut(BaseModel):
    url: str = Field(description="The link to share: it opens the private portfolio")
    expires_at: datetime = Field(description="The link stops working at this time (24 hours after creation)")


class PortfolioOut(BaseModel):
    """The private portfolio: texts in each language and the data the page draws from."""

    i18n: dict[str, dict[str, Any]]
    data: dict[str, Any]


# --- earnings (tax summary) ----------------------------------------------------------------------------
class CountryEarningOut(BaseModel):
    country: str
    currency: Currency
    vat_rate: Decimal = Field(description="Standard VAT of the country, in percent")
    payments: int
    gross: int = Field(description="Received, VAT included, in minor units")
    vat: int
    net: int


class EarningLineOut(BaseModel):
    paid_at: datetime
    shop_id: UUID
    shop_name: str
    country: str
    currency: Currency
    plan: str
    months: int
    method: str
    reference: str | None
    gross: int
    vat: int
    net: int


class EarningsOut(BaseModel):
    start: datetime
    end: datetime
    totals: list[CountryEarningOut]
    lines: list[EarningLineOut]


class PayPalConnectOut(BaseModel):
    url: str = Field(description="PayPal's sign-up page, then back to the app")


class PayPalStatusOut(BaseModel):
    ready: bool = Field(description="PayPal says the account can receive payments")
    connected: bool = Field(description="Payments to this shop are confirmed automatically")


class StripeOnboardingOut(BaseModel):
    url: str = Field(description="Stripe's form: identity and bank account, then back to the app")


class StripeStatusOut(BaseModel):
    ready: bool = Field(description="Stripe accepts card payments for this shop")
    subscription: SubscriptionOut
