"""Plans, subscriptions and per-shop features, managed by platform admins.

A shop starts on **Starter** (free demo for `TRIAL_DAYS`), then moves to **Standard** or **Business** for a
paid period. The plan gives a set of features and limits; an admin can switch any feature on or off for
one shop (an *override*), and enables the shop's payment account (SPI in the UEMOA, Stripe elsewhere,
ADR-0010) with its identifier at the provider.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Literal
from uuid import UUID

from gnango_kernel.errors import DomainError
from gnango_kernel.events import AggregateRoot
from gnango_kernel.markets import Market

from account.domain.events import PayoutAccountSubmitted, ShopReinstated, ShopSuspended, SubscriptionChanged

TRIAL_DAYS = 30
CONFIRM_WINDOW = timedelta(hours=24)  # how long the emailed link to confirm a payout account lives


def _digest(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


class SubscriptionRuleViolated(DomainError):
    code = "SUBSCRIPTION_RULE_VIOLATED"


class PlanLimitReached(DomainError):
    code = "PLAN_LIMIT_REACHED"


class Plan(StrEnum):
    STARTER = "starter"  # free demo
    STANDARD = "standard"
    BUSINESS = "business"


class Feature(StrEnum):
    SOCIAL_SHARE = "social.share"  # campaign text + images to share by hand (every plan)
    SOCIAL_FACEBOOK = "social.facebook"  # automatic posts + shop on Facebook and Instagram
    SOCIAL_WHATSAPP = "social.whatsapp"  # WhatsApp catalogue and campaigns
    SOCIAL_TIKTOK = "social.tiktok"  # TikTok Shop
    PAYMENTS_SPI = "payments.spi"  # BCEAO SPI (UEMOA shops)
    PAYMENTS_STRIPE = "payments.stripe"  # Stripe Connect (other markets)
    ANALYTICS = "analytics"  # the analysis screens (Business plan)


class Status(StrEnum):
    TRIAL = "trial"
    ACTIVE = "active"
    EXPIRED = "expired"  # the demo or the paid period ended: the shop is blocked until a payment
    SUSPENDED = "suspended"  # a platform admin suspended it


#: statuses in which members cannot use the shop (their data is kept)
BLOCKED = frozenset({Status.EXPIRED, Status.SUSPENDED})


class SuspensionReason(StrEnum):
    NON_PAYMENT = "non_payment"  # lifted by the next payment
    OTHER = "other"  # fraud, abuse, owner's request…: only an admin lifts it


@dataclass(frozen=True)
class Suspension:
    reason: SuspensionReason
    since: datetime
    by: UUID
    note: str | None = None


@dataclass(frozen=True)
class PlanSpec:
    plan: Plan
    features: frozenset[Feature]
    max_users: int | None  # None = unlimited
    max_products: int | None
    #: photos and videos of the shop's products, in MB (catalog refuses an upload beyond it)
    max_storage_mb: int | None = None


PLANS: dict[Plan, PlanSpec] = {
    # online payment is open to every plan (ADR-0010: SPI in the UEMOA, Stripe elsewhere); it still works only
    # once an admin has checked the shop's payout account
    Plan.STARTER: PlanSpec(
        Plan.STARTER,
        # the demo offers every social network, so the owner can try them all
        frozenset(
            {
                Feature.SOCIAL_SHARE,
                Feature.SOCIAL_FACEBOOK,
                Feature.SOCIAL_WHATSAPP,
                Feature.SOCIAL_TIKTOK,
                Feature.PAYMENTS_SPI,
                Feature.PAYMENTS_STRIPE,
            }
        ),
        max_users=2,
        max_products=200,
        max_storage_mb=1024,
    ),
    Plan.STANDARD: PlanSpec(
        Plan.STANDARD,
        frozenset(
            {
                Feature.SOCIAL_SHARE,
                Feature.SOCIAL_FACEBOOK,
                Feature.SOCIAL_WHATSAPP,
                Feature.PAYMENTS_SPI,
                Feature.PAYMENTS_STRIPE,
            }
        ),
        max_users=5,
        max_products=None,
        max_storage_mb=5120,
    ),
    Plan.BUSINESS: PlanSpec(
        Plan.BUSINESS, frozenset(Feature), max_users=None, max_products=None, max_storage_mb=20480
    ),
}

PLAN_DEFAULTS = dict(
    PLANS
)  # what the code ships; an admin's changes (plan_settings) replace entries of PLANS


def configure_plan(spec: PlanSpec) -> None:
    """Replace a plan's features and limits (an admin edited it)."""
    PLANS[spec.plan] = spec


def reset_plans() -> None:
    PLANS.update(PLAN_DEFAULTS)


def add_months(moment: datetime, months: int) -> datetime:
    """Same day `months` later, clamped to the month's last day (31 Jan + 1 month = 28/29 Feb)."""
    month = moment.month - 1 + months
    year, month = moment.year + month // 12, month % 12 + 1
    leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
    last = [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1]
    return moment.replace(year=year, month=month, day=min(moment.day, last))


@dataclass
class PaymentAccounts:
    """The shop's own accounts at the payment providers (the platform credentials are integrations)."""

    spi_enabled: bool = False
    spi_merchant_id: str | None = None  # merchant id / SPI alias at the participant
    stripe_enabled: bool = False
    stripe_account_id: str | None = None  # connected account, acct_…
    #: entered by the owner, waiting for the owner to confirm it from the link emailed to them
    spi_pending: bool = False
    stripe_pending: bool = False
    submitted_at: datetime | None = None
    submitted_by: UUID | None = None
    confirm_hash: str | None = None  # sha256 of the secret in the emailed link
    confirm_expires_at: datetime | None = None


@dataclass(eq=False)
class Subscription(AggregateRoot):
    shop_id: UUID
    market: Market
    plan: Plan = Plan.STARTER
    trial_ends_at: datetime | None = None
    period_start: datetime | None = None
    period_end: datetime | None = None
    overrides: dict[Feature, bool] = field(default_factory=dict)
    payments: PaymentAccounts = field(default_factory=PaymentAccounts)
    suspension: Suspension | None = None
    version: int = 0  # 0 = not stored yet

    @property
    def id(self) -> UUID:
        return self.shop_id

    # -- reading ----------------------------------------------------------------
    def status(self, now: datetime) -> Status:
        if self.suspension:
            return Status.SUSPENDED
        if self.plan is Plan.STARTER:
            return Status.TRIAL if self.trial_ends_at and now < self.trial_ends_at else Status.EXPIRED
        return Status.ACTIVE if self.period_end and now < self.period_end else Status.EXPIRED

    def ends_at(self) -> datetime | None:
        return self.trial_ends_at if self.plan is Plan.STARTER else self.period_end

    def blocked(self, now: datetime) -> bool:
        """Suspended by an admin, or automatically once the demo or the paid period has ended."""
        return self.status(now) in BLOCKED

    def features(self, now: datetime) -> frozenset[Feature]:
        if self.blocked(now):
            return frozenset()
        granted = set(PLANS[self.plan].features)
        for feature, on in self.overrides.items():
            (granted.add if on else granted.discard)(feature)
        # a payment feature works only once the shop's account is enabled at the provider
        if not (self.payments.spi_enabled and self.payments.spi_merchant_id):
            granted.discard(Feature.PAYMENTS_SPI)
        if not (self.payments.stripe_enabled and self.payments.stripe_account_id):
            granted.discard(Feature.PAYMENTS_STRIPE)
        return frozenset(granted)

    @property
    def limits(self) -> PlanSpec:
        return PLANS[self.plan]

    @property
    def payout_provider(self) -> Literal["spi", "stripe"]:
        """ADR-0010: UEMOA shops are paid through the BCEAO SPI, the others through Stripe Connect."""
        return "spi" if self.market is Market.UEMOA else "stripe"

    def check_users(self, active_or_invited: int) -> None:
        limit = self.limits.max_users
        if limit is not None and active_or_invited >= limit:
            raise PlanLimitReached(f"the {self.plan} plan allows {limit} users", limit=limit)

    # -- changes (admins) ---------------------------------------------------------
    @classmethod
    def start_trial(
        cls, shop_id: UUID, market: Market, now: datetime, days: int = TRIAL_DAYS
    ) -> Subscription:
        sub = cls(shop_id=shop_id, market=market)
        sub.change(now=now, plan=Plan.STARTER, trial_ends_at=now + timedelta(days=days))
        return sub

    def change(
        self,
        *,
        now: datetime,
        plan: Plan | None = None,
        trial_ends_at: datetime | None = None,
        period_start: datetime | None = None,
        period_end: datetime | None = None,
        features: dict[Feature, bool | None] | None = None,
        spi: tuple[bool, str | None] | None = None,
        stripe: tuple[bool, str | None] | None = None,
    ) -> None:
        if plan is not None:
            self.plan = plan
        if trial_ends_at is not None:
            self.trial_ends_at = trial_ends_at
        if period_start is not None:
            self.period_start = period_start
        if period_end is not None:
            self.period_end = period_end
        if self.plan is not Plan.STARTER and (plan is not None or period_end is not None):
            if not self.period_end:
                raise SubscriptionRuleViolated("a paid plan needs the end of its subscription period")
            if self.period_start and self.period_end <= self.period_start:
                raise SubscriptionRuleViolated("the subscription period must end after it starts")
        if self.plan is Plan.STARTER and not self.trial_ends_at:
            raise SubscriptionRuleViolated("the Starter demo needs an end date")
        for feature, on in (features or {}).items():
            if on is None:
                self.overrides.pop(feature, None)
            else:
                self.overrides[feature] = on
        if spi is not None:
            self._set_spi(*spi)
        if stripe is not None:
            self._set_stripe(*stripe)
        self.record(
            SubscriptionChanged(
                shop_id=self.shop_id,
                aggregate_id=self.shop_id,
                aggregate_version=self.version + 1,
                plan=self.plan.value,
                status=self.status(now).value,
                ends_at=self.ends_at(),
                features=sorted(f.value for f in self.features(now)),
                max_users=self.limits.max_users,
                max_products=self.limits.max_products,
                max_storage_mb=self.limits.max_storage_mb,
                stripe_account_id=self._enabled_stripe_account(),
                spi_merchant_id=self.payments.spi_merchant_id if self.payments.spi_enabled else None,
            )
        )

    def _enabled_stripe_account(self) -> str | None:
        p = self.payments
        return p.stripe_account_id if p.stripe_enabled and p.stripe_account_id else None

    def suspend(self, *, now: datetime, by: UUID, reason: SuspensionReason, note: str | None = None) -> None:
        cleaned = (note or "").strip() or None
        if cleaned and len(cleaned) > 500:
            raise SubscriptionRuleViolated("the note is limited to 500 characters", field="note")
        self.suspension = Suspension(reason=reason, since=now, by=by, note=cleaned)
        self.record(
            ShopSuspended(
                shop_id=self.shop_id,
                aggregate_id=self.shop_id,
                aggregate_version=self.version + 1,
                reason=reason.value,
                note=cleaned,
                by=by,
            )
        )
        self._changed(now)

    def reinstate(self, *, now: datetime, by: UUID | None) -> None:
        """Lift the admin's suspension. An expired period still blocks the shop: record a payment for that."""
        if self.suspension is None:
            return
        self.suspension = None
        self.record(
            ShopReinstated(
                shop_id=self.shop_id, aggregate_id=self.shop_id, aggregate_version=self.version + 1, by=by
            )
        )
        self._changed(now)

    def apply_payment(self, *, now: datetime, plan: Plan, months: int) -> None:
        """A paid period: extends the current one (or starts today if it ended) and reopens a shop that was
        blocked for non-payment. A suspension for another reason stays until an admin lifts it."""
        if plan is Plan.STARTER:
            raise SubscriptionRuleViolated(
                "the Starter demo is free: choose Standard or Business", field="plan"
            )
        if not 1 <= months <= 24:
            raise SubscriptionRuleViolated("pay for 1 to 24 months", field="months")
        running = self.plan is not Plan.STARTER and self.period_end is not None and self.period_end > now
        start = self.period_end if running and self.period_end else now
        if self.suspension and self.suspension.reason is SuspensionReason.NON_PAYMENT:
            self.reinstate(now=now, by=None)
        self.change(
            now=now,
            plan=plan,
            period_start=self.period_start if running else now,
            period_end=add_months(start, months),
        )

    def _changed(self, now: datetime) -> None:
        self.change(now=now)  # publishes the new status and features

    # -- changes (owners) ---------------------------------------------------------
    def submit_payout_account(
        self, *, now: datetime, by: UUID, account_id: str, confirmation: bool = True
    ) -> str | None:
        """The owner enters where the shop is paid. Online payments stop until the owners confirm it from the
        link emailed to them (a stolen session cannot redirect the money silently); no admin is involved.
        Returns the link's secret, or None when it is active at once (`confirmation=False`: no email)."""
        provider = self.payout_provider
        current = self.payments.spi_merchant_id if provider == "spi" else self.payments.stripe_account_id
        enabled = self.payments.spi_enabled if provider == "spi" else self.payments.stripe_enabled
        if current == account_id.strip() and enabled:
            return None  # unchanged and already active
        setter = self._set_spi if provider == "spi" else self._set_stripe
        setter(not confirmation, account_id)
        if confirmation:
            if provider == "spi":
                self.payments.spi_pending = True
            else:
                self.payments.stripe_pending = True
        self.payments.submitted_at, self.payments.submitted_by = now, by
        secret = secrets.token_urlsafe(24) if confirmation else None
        self.payments.confirm_hash = _digest(secret) if secret else None
        self.payments.confirm_expires_at = now + CONFIRM_WINDOW if secret else None
        p = self.payments
        cleaned = (p.spi_merchant_id if provider == "spi" else p.stripe_account_id) or ""
        self.record(
            PayoutAccountSubmitted(
                shop_id=self.shop_id,
                aggregate_id=self.shop_id,
                aggregate_version=self.version + 1,
                provider=provider,
                account_hint=f"…{cleaned[-4:]}" if len(cleaned) > 6 else "…",
                by=by,
            )
        )
        self._changed(now)  # announced: sales stops offering online payment until it is confirmed
        return secret

    def attach_stripe_account(self, *, now: datetime, by: UUID, account_id: str) -> None:
        """Gnango created the shop's Stripe account itself: it is attached, off until the owner finishes
        Stripe's form (`activate_stripe_account`). Nothing to confirm by email: the owner typed nothing."""
        if self.payout_provider != "stripe":
            raise SubscriptionRuleViolated("this shop is paid through SPI, not Stripe", field="stripe")
        self._set_stripe(False, account_id)
        self.payments.submitted_at, self.payments.submitted_by = now, by
        self.payments.confirm_hash = self.payments.confirm_expires_at = None
        self._changed(now)

    def activate_stripe_account(self, *, now: datetime) -> None:
        if not self.payments.stripe_account_id:
            raise SubscriptionRuleViolated("no Stripe account yet", field="stripe")
        if self.payments.stripe_enabled:
            return
        self._set_stripe(True, None)
        self._changed(now)

    def payout_account_hint(self) -> str:
        p = self.payments
        cleaned = (p.spi_merchant_id if self.payout_provider == "spi" else p.stripe_account_id) or ""
        return f"…{cleaned[-4:]}" if len(cleaned) > 6 else "…"

    def confirm_payout_account(self, *, now: datetime, secret: str) -> None:
        """The owner clicked the emailed link: the account becomes active. One use, limited in time."""
        p = self.payments
        pending = p.spi_pending or p.stripe_pending
        if (
            not pending
            or not p.confirm_hash
            or p.confirm_expires_at is None
            or now >= p.confirm_expires_at
            or not hmac.compare_digest(p.confirm_hash, _digest(secret))
        ):
            raise SubscriptionRuleViolated(
                "this confirmation link is not valid any more: enter the account again", field="token"
            )
        if self.payout_provider == "spi":
            self._set_spi(True, None)
        else:
            self._set_stripe(True, None)
        p.confirm_hash = p.confirm_expires_at = None
        self._changed(now)

    def _set_spi(self, enabled: bool, merchant_id: str | None) -> None:
        if merchant_id is not None:
            cleaned = merchant_id.strip()
            if not 3 <= len(cleaned) <= 120 or any(ord(c) < 32 for c in cleaned):
                raise SubscriptionRuleViolated(
                    "SPI merchant id must be 3-120 characters", field="spi_merchant_id"
                )
            self.payments.spi_merchant_id = cleaned
        if enabled:
            if self.market is not Market.UEMOA:
                raise SubscriptionRuleViolated("SPI is only for shops in the UEMOA (ADR-0010)", field="spi")
            if not self.payments.spi_merchant_id:
                raise SubscriptionRuleViolated(
                    "enter the shop's SPI merchant id first", field="spi_merchant_id"
                )
        self.payments.spi_enabled = enabled
        self.payments.spi_pending = False

    def _set_stripe(self, enabled: bool, account_id: str | None) -> None:
        if account_id is not None:
            cleaned = account_id.strip()
            if not re.fullmatch(r"acct_[A-Za-z0-9]{8,64}", cleaned):
                raise SubscriptionRuleViolated(
                    "Stripe connected account id looks like acct_1A2b3C…", field="stripe_account_id"
                )
            self.payments.stripe_account_id = cleaned
        if enabled:
            if self.market is Market.UEMOA:
                raise SubscriptionRuleViolated(
                    "UEMOA shops are paid through SPI, not Stripe (ADR-0010)", field="stripe"
                )
            if not self.payments.stripe_account_id:
                raise SubscriptionRuleViolated(
                    "enter the shop's Stripe account id first", field="stripe_account_id"
                )
        self.payments.stripe_enabled = enabled
        self.payments.stripe_pending = False
