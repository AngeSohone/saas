"""PostgreSQL adapters (SQLModel tables <-> domain aggregates)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from gnango_db.uow import SqlUnitOfWork, TrackingRepository
from gnango_kernel.errors import AlreadyExists, VersionConflict
from gnango_kernel.money import Currency, Money
from gnango_kernel.permissions import Role
from sqlalchemy import Engine
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from account.domain.billing import PaymentMethod, PaymentStatus, SubscriptionPayment
from account.domain.integrations import IntegrationEnvironment, PlatformIntegration, Provider, SealedSecret
from account.domain.model import Invitation, InvitationStatus, Member, Shop
from account.domain.subscriptions import (
    Feature,
    PaymentAccounts,
    Plan,
    Subscription,
    Suspension,
    SuspensionReason,
)
from account.infrastructure.tables import (
    InvitationRow,
    MemberRow,
    PlanSettingsRow,
    PlatformIntegrationRow,
    ShopRow,
    SubscriptionPaymentRow,
    SubscriptionRow,
)


def _to_shop(row: ShopRow, members: list[MemberRow]) -> Shop:
    return Shop(
        id=row.id,
        name=row.name,
        slug=row.slug or "",
        country=row.country,
        currency=Currency(row.currency),
        tax_rate=row.tax_rate,
        languages=list(row.languages),
        return_window_days=row.return_window_days,
        delivery_fee=row.delivery_fee,
        free_delivery_from=row.free_delivery_from,
        express_fee=row.express_fee,
        logo=row.logo,
        manual_payments=dict(row.manual_payments or {}),
        siret=row.siret,
        product_types=list(row.product_types or []),
        members=[Member(m.user_id, m.email, Role(m.role), m.active) for m in members],
        version=row.version,
    )


def _to_invitation(row: InvitationRow) -> Invitation:
    return Invitation(
        id=row.id,
        shop_id=row.shop_id,
        email=row.email,
        role=Role(row.role),
        token=row.token,
        expires_at=row.expires_at,
        invited_by=row.invited_by,
        status=InvitationStatus(row.status),
        accepted_by=row.accepted_by,
        version=row.version,
    )


class SqlShopRepository(TrackingRepository):
    def __init__(self, session: Session) -> None:
        super().__init__()
        self._s = session

    def _members(self, shop_id: UUID) -> list[MemberRow]:
        return list(self._s.exec(select(MemberRow).where(MemberRow.shop_id == shop_id)).all())

    def get(self, shop_id: UUID) -> Shop | None:
        row = self._s.get(ShopRow, shop_id)
        return self._track(_to_shop(row, self._members(shop_id))) if row else None

    def add(self, shop: Shop) -> None:
        self._s.add(
            ShopRow(
                id=shop.id,
                name=shop.name,
                slug=shop.slug,
                country=shop.country,
                currency=shop.currency.value,
                tax_rate=shop.tax_rate,
                languages=shop.languages,
                return_window_days=shop.return_window_days,
                delivery_fee=shop.delivery_fee,
                free_delivery_from=shop.free_delivery_from,
                express_fee=shop.express_fee,
                product_types=list(shop.product_types),
                version=shop.version,
            )
        )
        self._s.flush()
        self._write_members(shop)
        self._track(shop)

    def save(self, shop: Shop) -> None:
        row = self._s.get(ShopRow, shop.id, with_for_update=True, populate_existing=True)
        if row is None or row.version != shop.version:
            raise VersionConflict("shop was modified by someone else")
        row.name, row.currency, row.tax_rate = shop.name, shop.currency.value, shop.tax_rate
        row.slug = shop.slug or None
        row.languages, row.return_window_days = list(shop.languages), shop.return_window_days
        row.delivery_fee, row.free_delivery_from = shop.delivery_fee, shop.free_delivery_from
        row.express_fee = shop.express_fee
        row.logo = shop.logo
        row.manual_payments = dict(shop.manual_payments)
        row.siret = shop.siret
        row.product_types = list(shop.product_types)
        row.version = shop.version = shop.version + 1
        self._s.add(row)
        try:
            self._s.flush()
        except IntegrityError as e:  # two shops asked for the same address at once
            raise AlreadyExists("this address is already taken", code="SLUG_TAKEN") from e
        self._write_members(shop)
        self._track(shop)

    def _write_members(self, shop: Shop) -> None:
        existing = {m.user_id: m for m in self._members(shop.id)}
        for member in shop.members:
            row = existing.get(member.user_id) or MemberRow(
                shop_id=shop.id, user_id=member.user_id, email=member.email, role=member.role.value
            )
            row.email, row.role, row.active = member.email, member.role.value, member.active
            self._s.add(row)

    def slug_taken(self, slug: str, *, excluding: UUID | None = None) -> bool:
        """Needs a system unit of work: shops are tenant-scoped, the address is unique across all of them."""
        found = self._s.exec(select(ShopRow.id).where(ShopRow.slug == slug)).first()
        return found is not None and found != excluding

    def all(self) -> list[Shop]:
        rows = self._s.exec(select(ShopRow).order_by(col(ShopRow.dt_created).desc())).all()
        members: dict[UUID, list[MemberRow]] = {}
        for m in self._s.exec(select(MemberRow)).all():
            members.setdefault(m.shop_id, []).append(m)
        return [_to_shop(r, members.get(r.id, [])) for r in rows]

    def for_user(self, user_id: UUID) -> list[Shop]:
        shop_ids = self._s.exec(select(MemberRow.shop_id).where(MemberRow.user_id == user_id)).all()
        rows = self._s.exec(select(ShopRow).where(col(ShopRow.id).in_(shop_ids)).order_by(ShopRow.name)).all()
        return [_to_shop(r, self._members(r.id)) for r in rows]


class SqlInvitationRepository(TrackingRepository):
    def __init__(self, session: Session) -> None:
        super().__init__()
        self._s = session

    def get(self, invitation_id: UUID) -> Invitation | None:
        row = self._s.get(InvitationRow, invitation_id)
        return self._track(_to_invitation(row)) if row else None

    def by_token(self, token: str) -> Invitation | None:
        row = self._s.exec(select(InvitationRow).where(InvitationRow.token == token)).first()
        return self._track(_to_invitation(row)) if row else None

    def add(self, invitation: Invitation) -> None:
        self._s.add(
            InvitationRow(
                id=invitation.id,
                shop_id=invitation.shop_id,
                email=invitation.email,
                role=invitation.role.value,
                token=invitation.token,
                expires_at=invitation.expires_at,
                invited_by=invitation.invited_by,
                status=invitation.status.value,
                version=invitation.version,
            )
        )
        self._track(invitation)

    def save(self, invitation: Invitation) -> None:
        row = self._s.get(InvitationRow, invitation.id, with_for_update=True, populate_existing=True)
        if row is None or row.version != invitation.version:
            raise VersionConflict("invitation was modified by someone else")
        row.status, row.accepted_by = invitation.status.value, invitation.accepted_by
        row.version = invitation.version = invitation.version + 1
        self._s.add(row)
        self._track(invitation)

    def pending_for_shop(self, shop_id: UUID) -> list[Invitation]:
        rows = self._s.exec(
            select(InvitationRow)
            .where(InvitationRow.shop_id == shop_id, InvitationRow.status == InvitationStatus.PENDING.value)
            .order_by(col(InvitationRow.dt_created).desc())
        ).all()
        return [_to_invitation(r) for r in rows]


def _to_integration(row: PlatformIntegrationRow) -> PlatformIntegration:
    return PlatformIntegration(
        provider=Provider(row.provider),
        environment=IntegrationEnvironment(row.environment),
        enabled=row.enabled,
        settings=dict(row.settings),
        secrets={n: SealedSecret(s["ciphertext"].encode(), s["hint"]) for n, s in row.secrets.items()},
        version=row.version,
        updated_at=row.dt_updated,
        updated_by=row.updated_by,
    )


def _write_integration(row: PlatformIntegrationRow, integration: PlatformIntegration) -> None:
    row.environment, row.enabled = integration.environment.value, integration.enabled
    row.settings = dict(integration.settings)
    row.secrets = {
        n: {"ciphertext": s.ciphertext.decode(), "hint": s.hint} for n, s in integration.secrets.items()
    }
    row.updated_by = integration.updated_by


class SqlIntegrationRepository(TrackingRepository):
    def __init__(self, session: Session) -> None:
        super().__init__()
        self._s = session

    def get(self, provider: Provider) -> PlatformIntegration | None:
        row = self._s.get(PlatformIntegrationRow, provider.value)
        return self._track(_to_integration(row)) if row else None

    def all(self) -> list[PlatformIntegration]:
        rows = self._s.exec(select(PlatformIntegrationRow).order_by(PlatformIntegrationRow.provider)).all()
        return [_to_integration(r) for r in rows]

    def add(self, integration: PlatformIntegration) -> None:
        row = PlatformIntegrationRow(
            provider=integration.provider.value, environment="", settings={}, secrets={}
        )
        _write_integration(row, integration)
        row.version = integration.version = 1
        self._s.add(row)
        self._track(integration)

    def save(self, integration: PlatformIntegration) -> None:
        row = self._s.get(
            PlatformIntegrationRow, integration.provider.value, with_for_update=True, populate_existing=True
        )
        if row is None or row.version != integration.version:
            raise VersionConflict("integration was modified by someone else")
        _write_integration(row, integration)
        row.version = integration.version = integration.version + 1
        self._s.add(row)
        self._track(integration)


def _to_subscription(row: SubscriptionRow, market) -> Subscription:  # type: ignore[no-untyped-def]
    return Subscription(
        shop_id=row.shop_id,
        market=market,
        plan=Plan(row.plan),
        trial_ends_at=row.trial_ends_at,
        period_start=row.period_start,
        period_end=row.period_end,
        overrides={Feature(k): v for k, v in row.overrides.items() if k in Feature._value2member_map_},
        payments=PaymentAccounts(
            row.spi_enabled,
            row.spi_merchant_id,
            row.stripe_enabled,
            row.stripe_account_id,
            spi_pending=row.spi_pending,
            stripe_pending=row.stripe_pending,
            submitted_at=row.payout_submitted_at,
            submitted_by=row.payout_submitted_by,
            confirm_hash=row.payout_confirm_hash,
            confirm_expires_at=row.payout_confirm_expires_at,
        ),
        suspension=Suspension(
            reason=SuspensionReason(row.suspension_reason),
            since=row.suspended_at,
            by=row.suspended_by,
            note=row.suspension_note,
        )
        if row.suspension_reason and row.suspended_at and row.suspended_by
        else None,
        version=row.version,
    )


def _write_subscription(row: SubscriptionRow, sub: Subscription) -> None:
    row.plan, row.trial_ends_at = sub.plan.value, sub.trial_ends_at
    row.period_start, row.period_end = sub.period_start, sub.period_end
    row.overrides = {f.value: on for f, on in sub.overrides.items()}
    p = sub.payments
    row.spi_enabled, row.spi_merchant_id = p.spi_enabled, p.spi_merchant_id
    row.stripe_enabled, row.stripe_account_id = p.stripe_enabled, p.stripe_account_id
    row.spi_pending, row.stripe_pending = p.spi_pending, p.stripe_pending
    row.payout_submitted_at, row.payout_submitted_by = p.submitted_at, p.submitted_by
    row.payout_confirm_hash, row.payout_confirm_expires_at = p.confirm_hash, p.confirm_expires_at
    s = sub.suspension
    row.suspension_reason = s.reason.value if s else None
    row.suspension_note, row.suspended_at, row.suspended_by = (
        (s.note, s.since, s.by) if s else (None, None, None)
    )


class SqlSubscriptionRepository(TrackingRepository):
    def __init__(self, session: Session) -> None:
        super().__init__()
        self._s = session

    def _market(self, shop_id: UUID):  # type: ignore[no-untyped-def]
        shop = self._s.get(ShopRow, shop_id)
        from gnango_kernel.markets import market_for_country

        return market_for_country(shop.country) if shop else None

    def get(self, shop_id: UUID) -> Subscription | None:
        row = self._s.get(SubscriptionRow, shop_id)
        return self._track(_to_subscription(row, self._market(shop_id))) if row else None

    def all(self) -> list[Subscription]:
        from gnango_kernel.markets import market_for_country

        countries = {r.id: r.country for r in self._s.exec(select(ShopRow)).all()}
        return [
            _to_subscription(r, market_for_country(countries[r.shop_id]))
            for r in self._s.exec(select(SubscriptionRow)).all()
            if r.shop_id in countries
        ]

    def add(self, subscription: Subscription) -> None:
        row = SubscriptionRow(shop_id=subscription.shop_id, plan="", overrides={})
        _write_subscription(row, subscription)
        row.version = subscription.version = 1
        self._s.add(row)
        self._track(subscription)

    def save(self, subscription: Subscription) -> None:
        row = self._s.get(SubscriptionRow, subscription.shop_id, with_for_update=True, populate_existing=True)
        if row is None or row.version != subscription.version:
            raise VersionConflict("subscription was modified by someone else")
        _write_subscription(row, subscription)
        row.version = subscription.version = subscription.version + 1
        self._s.add(row)
        self._track(subscription)


def _to_payment(row: SubscriptionPaymentRow) -> SubscriptionPayment:
    return SubscriptionPayment(
        id=row.id,
        shop_id=row.shop_id,
        plan=Plan(row.plan),
        months=row.months,
        amount=Money(row.amount_minor, Currency(row.currency)),
        method=PaymentMethod(row.method),
        status=PaymentStatus(row.status),
        created_at=row.created_at,
        created_by=row.created_by,
        reference=row.reference,
        provider_ref=row.provider_ref,
        checkout_url=row.checkout_url,
        paid_at=row.paid_at,
        version=row.version,
    )


def _write_payment(row: SubscriptionPaymentRow, p: SubscriptionPayment) -> None:
    row.plan, row.months, row.method, row.status = p.plan.value, p.months, p.method.value, p.status.value
    row.amount_minor, row.currency = p.amount.amount_minor, p.amount.currency.value
    row.reference, row.provider_ref, row.checkout_url = p.reference, p.provider_ref, p.checkout_url
    row.created_at, row.created_by, row.paid_at = p.created_at, p.created_by, p.paid_at


class SqlPaymentRepository(TrackingRepository):
    def __init__(self, session: Session) -> None:
        super().__init__()
        self._s = session

    def get(self, payment_id: UUID) -> SubscriptionPayment | None:
        row = self._s.get(SubscriptionPaymentRow, payment_id)
        return self._track(_to_payment(row)) if row else None

    def for_shop(self, shop_id: UUID) -> list[SubscriptionPayment]:
        rows = self._s.exec(
            select(SubscriptionPaymentRow)
            .where(SubscriptionPaymentRow.shop_id == shop_id)
            .order_by(col(SubscriptionPaymentRow.created_at).desc())
        ).all()
        return [_to_payment(r) for r in rows]

    def paid_between(self, start: datetime, end: datetime) -> list[SubscriptionPayment]:
        rows = self._s.exec(
            select(SubscriptionPaymentRow)
            .where(
                SubscriptionPaymentRow.status == PaymentStatus.PAID.value,
                col(SubscriptionPaymentRow.paid_at) >= start,
                col(SubscriptionPaymentRow.paid_at) < end,
            )
            .order_by(col(SubscriptionPaymentRow.paid_at))
        ).all()
        return [_to_payment(r) for r in rows]

    def add(self, payment: SubscriptionPayment) -> None:
        row = SubscriptionPaymentRow(
            id=payment.id,
            shop_id=payment.shop_id,
            plan="",
            months=0,
            amount_minor=0,
            currency="",
            method="",
            status="",
            created_at=payment.created_at,
            created_by=payment.created_by,
        )
        _write_payment(row, payment)
        row.version = payment.version = 1
        self._s.add(row)
        self._track(payment)

    def save(self, payment: SubscriptionPayment) -> None:
        row = self._s.get(SubscriptionPaymentRow, payment.id, with_for_update=True, populate_existing=True)
        if row is None or row.version != payment.version:
            raise VersionConflict("payment was modified by someone else")
        _write_payment(row, payment)
        row.version = payment.version = payment.version + 1
        self._s.add(row)
        self._track(payment)


class SqlPlanSettingsRepository(TrackingRepository):
    def __init__(self, session: Session) -> None:
        super().__init__()
        self._s = session

    def all(self) -> dict[str, dict[str, Any]]:
        return {r.plan: dict(r.data) for r in self._s.exec(select(PlanSettingsRow)).all()}

    def put(self, plan: str, data: dict[str, Any], updated_by: UUID) -> None:
        row = self._s.get(PlanSettingsRow, plan) or PlanSettingsRow(plan=plan, data={})
        row.data, row.updated_by = data, updated_by
        self._s.add(row)


class SqlAccountUow(SqlUnitOfWork):
    shops: SqlShopRepository
    invitations: SqlInvitationRepository
    integrations: SqlIntegrationRepository
    subscriptions: SqlSubscriptionRepository
    payments: SqlPaymentRepository
    plan_settings: SqlPlanSettingsRepository

    def _repositories(self, session: Session) -> list[TrackingRepository]:
        self.shops = SqlShopRepository(session)
        self.invitations = SqlInvitationRepository(session)
        self.integrations = SqlIntegrationRepository(session)
        self.subscriptions = SqlSubscriptionRepository(session)
        self.payments = SqlPaymentRepository(session)
        self.plan_settings = SqlPlanSettingsRepository(session)
        return [
            self.shops,
            self.invitations,
            self.integrations,
            self.subscriptions,
            self.payments,
            self.plan_settings,
        ]


def sql_uow_factory(engine: Engine):  # type: ignore[no-untyped-def]
    def factory(shop_id: UUID | None = None, *, system: bool = False) -> SqlAccountUow:
        return SqlAccountUow(engine, "account", shop_id, system=system)

    return factory
