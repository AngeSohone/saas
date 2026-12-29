"""Platform administration API (Keycloak realm role `admin`): payment and social-network integrations."""

from __future__ import annotations

import csv
import io
import logging
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi import BackgroundTasks, Depends, Query, Request, Response
from gnango_kernel.permissions import Role
from gnango_web.auth import Claims, current_claims
from gnango_web.http_cache import NO_STORE, strong_etag
from gnango_web.versioning import api_router

from account.application import billing as billing_uc
from account.application import earnings as earnings_uc
from account.application import integrations as uc
from account.application import plans as plans_uc
from account.application import platform_shops as shops_uc
from account.application import portfolio as portfolio_uc
from account.domain.subscriptions import Plan
from account.interfaces.api.schemas import (
    AdminShopCreatedOut,
    AdminShopCreateIn,
    AdminShopOut,
    AdminShopProductTypesIn,
    AdminShopRenameIn,
    CountryEarningOut,
    EarningLineOut,
    EarningsOut,
    IntegrationOut,
    IntegrationPatchIn,
    PaymentOut,
    PlanOut,
    PlanUpdateIn,
    PortfolioLinkOut,
    RecordPaymentIn,
    SubscriptionOut,
    SubscriptionPatchIn,
    SuspendIn,
    plan_catalogue,
    plan_out,
)

log = logging.getLogger(__name__)

router = api_router("v1", tags=["admin"])


def _operator(claims: Claims = Depends(current_claims)) -> uc.Operator:
    return uc.Operator(user_id=claims.subject, is_admin=claims.is_admin)


def _out(integration) -> Response:  # type: ignore[no-untyped-def]
    # never cached anywhere: the body describes secrets (masked) and who changed them
    return Response(
        IntegrationOut.of(integration).model_dump_json(),
        media_type="application/json",
        headers={"ETag": strong_etag(integration.version), "Cache-Control": NO_STORE},
    )


def _if_match(request: Request) -> int | None:
    """Optional here: the first configuration has nothing to match. Sent, it must be current."""
    raw = request.headers.get("If-Match")
    if not raw:
        return None
    try:
        return int(raw.strip().removeprefix("W/").strip('"'))
    except ValueError:
        return -1


@router.get(
    "/admin/integrations", response_model=list[IntegrationOut], summary="Payment and social integrations"
)
def list_integrations(request: Request, operator: uc.Operator = Depends(_operator)) -> Response:
    items = uc.ListIntegrations(request.app.state.uow_factory)(operator)
    body = "[" + ",".join(IntegrationOut.of(i).model_dump_json() for i in items) + "]"
    return Response(body, media_type="application/json", headers={"Cache-Control": NO_STORE})


@router.get("/admin/integrations/{provider}", response_model=IntegrationOut, summary="One integration")
def get_integration(provider: str, request: Request, operator: uc.Operator = Depends(_operator)) -> Response:
    return _out(uc.GetIntegration(request.app.state.uow_factory)(operator, provider))


@router.patch(
    "/admin/integrations/{provider}",
    response_model=IntegrationOut,
    summary="Configure an integration (secrets are write-only; If-Match once configured)",
)
def patch_integration(
    provider: str, body: IntegrationPatchIn, request: Request, operator: uc.Operator = Depends(_operator)
) -> Response:
    state = request.app.state
    integration = uc.ConfigureIntegration(state.uow_factory, state.secret_box, state.clock)(
        operator,
        provider,
        expected_version=_if_match(request),
        environment=body.environment,
        enabled=body.enabled,
        settings=body.settings,
        secrets=body.secrets,
    )
    return _out(integration)


@router.post(
    "/admin/portfolio-links",
    status_code=201,
    response_model=PortfolioLinkOut,
    summary="Create a link to the private portfolio, valid for 24 hours",
)
def create_portfolio_link(request: Request, operator: uc.Operator = Depends(_operator)) -> Response:
    state = request.app.state
    issued = portfolio_uc.CreatePortfolioLink(state.settings.portfolio_secret, state.clock)(operator)
    out = PortfolioLinkOut(
        url=f"{state.settings.web_app_url}/portfolio?t={issued.token}", expires_at=issued.expires_at
    )
    return Response(
        out.model_dump_json(),
        status_code=201,
        media_type="application/json",
        headers={"Cache-Control": NO_STORE},
    )


# --- shops, plans and subscriptions -------------------------------------------------------------------------
def _shop_out(request: Request, o: shops_uc.ShopOverview) -> AdminShopOut:
    now = request.app.state.clock.now()
    owner_invite = next((i for i in o.pending_invitations if i.role is Role.OWNER), None)
    return AdminShopOut(
        id=o.shop.id,
        name=o.shop.name,
        slug=o.shop.slug,
        country=o.shop.country,
        market=o.shop.market,
        currency=o.shop.currency,
        tax_rate=o.shop.tax_rate,
        owners=[m.email for m in o.shop.members if m.active and m.role is Role.OWNER],
        members=sum(m.active for m in o.shop.members),
        pending_owner=owner_invite.email if owner_invite else None,
        product_types=o.shop.product_types,
        subscription=SubscriptionOut.of(o.subscription, now) if o.subscription else None,
    )


def _invalidate_authz(request: Request, shop_id: UUID) -> None:
    request.app.state.cache.delete_prefix(f"authz:{shop_id}:")


@router.get("/admin/plans", response_model=list[PlanOut], summary="Plans: Starter (demo), Standard, Business")
def plans(operator: uc.Operator = Depends(_operator)) -> list[PlanOut]:
    operator.require_admin()
    return plan_catalogue()


@router.put(
    "/admin/plans/{plan}",
    response_model=PlanOut,
    summary=(
        "Edit a plan: its features, user, product and storage limits"
        " and monthly prices (applies to every shop)"
    ),
)
def update_plan(
    plan: Plan, body: PlanUpdateIn, request: Request, operator: uc.Operator = Depends(_operator)
) -> PlanOut:
    change = plans_uc.PlanChange(
        plan=plan,
        features=frozenset(body.features),
        max_users=body.max_users,
        max_products=body.max_products,
        prices={m.currency: m.to_money() for m in body.prices},
        max_storage_mb=body.max_storage_mb,
    )
    spec = plans_uc.UpdatePlan(request.app.state.uow_factory)(operator, change)
    request.app.state.cache.delete_prefix("authz:")  # every shop's rights may have changed
    return plan_out(spec)


@router.get("/admin/shops", response_model=list[AdminShopOut], summary="Every shop with its owners and plan")
def list_shops(
    request: Request, q: str | None = None, operator: uc.Operator = Depends(_operator)
) -> Response:
    items = shops_uc.ListShops(request.app.state.uow_factory)(operator, q)
    body = "[" + ",".join(_shop_out(request, o).model_dump_json() for o in items) + "]"
    return Response(body, media_type="application/json", headers={"Cache-Control": NO_STORE})


def _invite_owner(mailer: Any, provisioner: Any, **mail: Any) -> None:
    """Create the owner's sign-in account (when configured), then e-mail the invitation with its password.
    A provisioning failure never blocks the invitation: the owner then needs an account made by hand."""
    password = None
    if provisioner.enabled:
        try:
            password = provisioner.provision(mail["to"])
        except Exception:
            log.exception("owner account not created")
    mailer.send_invitation(**mail, temporary_password=password)


@router.post(
    "/admin/shops",
    status_code=201,
    response_model=AdminShopCreatedOut,
    summary="Open a shop on the Starter demo and invite its owner",
)
def create_shop(
    body: AdminShopCreateIn,
    request: Request,
    background: BackgroundTasks,
    operator: uc.Operator = Depends(_operator),
) -> Response:
    state = request.app.state
    overview, invitation = shops_uc.CreateShopForOwner(
        state.uow_factory, state.clock, state.settings.invitation_ttl_days
    )(
        operator,
        name=body.name,
        country=body.country,
        owner_email=str(body.owner_email),
        currency=body.currency,
        trial_days=body.trial_days,
        plan=body.plan,
        product_types=body.product_types,
    )
    link = f"{state.settings.web_app_url}/invitations/{invitation.token}"
    if state.mailer.enabled:
        background.add_task(
            _invite_owner,
            state.mailer,
            state.provisioner,
            to=str(body.owner_email),
            shop_name=overview.shop.name,
            role=invitation.role.value,
            link=link,
            language=overview.shop.languages[0],
            expires_in_days=state.settings.invitation_ttl_days,
        )
    out = AdminShopCreatedOut(
        shop=_shop_out(request, overview), invitation_url=link, emailed=bool(state.mailer.enabled)
    )
    return Response(
        out.model_dump_json(),
        background=background,
        status_code=201,
        media_type="application/json",
        headers={"Cache-Control": NO_STORE},
    )


@router.get("/admin/shops/{shop_id}", response_model=AdminShopOut, summary="One shop")
def get_shop(shop_id: UUID, request: Request, operator: uc.Operator = Depends(_operator)) -> Response:
    overview = shops_uc.GetShopOverview(request.app.state.uow_factory)(operator, shop_id)
    out = _shop_out(request, overview)
    version = out.subscription.version if out.subscription else 0
    return Response(
        out.model_dump_json(),
        media_type="application/json",
        headers={"ETag": strong_etag(version), "Cache-Control": NO_STORE},
    )


@router.patch(
    "/admin/shops/{shop_id}",
    response_model=AdminShopOut,
    summary="Rename a shop (its address stays the same)",
)
def rename_shop(
    shop_id: UUID, body: AdminShopRenameIn, request: Request, operator: uc.Operator = Depends(_operator)
) -> Response:
    overview = shops_uc.RenameShop(request.app.state.uow_factory)(operator, shop_id, name=body.name)
    _invalidate_authz(request, shop_id)
    out = _shop_out(request, overview)
    return Response(
        out.model_dump_json(),
        media_type="application/json",
        headers={
            "ETag": strong_etag(overview.subscription.version if overview.subscription else 0),
            "Cache-Control": NO_STORE,
        },
    )


@router.put(
    "/admin/shops/{shop_id}/product-types",
    response_model=AdminShopOut,
    summary="Set what a shop sells: the catalogue adds a category for each new type",
)
def put_product_types(
    shop_id: UUID, body: AdminShopProductTypesIn, request: Request, operator: uc.Operator = Depends(_operator)
) -> Response:
    overview = shops_uc.SetShopProductTypes(request.app.state.uow_factory)(
        operator, shop_id, product_types=body.product_types
    )
    _invalidate_authz(request, shop_id)
    out = _shop_out(request, overview)
    return Response(
        out.model_dump_json(),
        media_type="application/json",
        headers={
            "ETag": strong_etag(overview.subscription.version if overview.subscription else 0),
            "Cache-Control": NO_STORE,
        },
    )


@router.patch(
    "/admin/shops/{shop_id}/subscription",
    response_model=AdminShopOut,
    summary="Change plan, demo/paid period, features and payment accounts (If-Match: subscription version)",
)
def patch_subscription(
    shop_id: UUID, body: SubscriptionPatchIn, request: Request, operator: uc.Operator = Depends(_operator)
) -> Response:
    state = request.app.state
    overview = shops_uc.ChangeSubscription(state.uow_factory, state.clock)(
        operator,
        shop_id,
        expected_version=_if_match(request),
        plan=body.plan,
        trial_ends_at=body.trial_ends_at,
        period_start=body.period_start,
        period_end=body.period_end,
        features=body.features,
        spi=(body.spi.enabled, body.spi.account_id) if body.spi else None,
        stripe=(body.stripe.enabled, body.stripe.account_id) if body.stripe else None,
    )
    _invalidate_authz(request, shop_id)  # features reach the shop on its next request
    out = _shop_out(request, overview)
    return Response(
        out.model_dump_json(),
        media_type="application/json",
        headers={
            "ETag": strong_etag(overview.subscription.version if overview.subscription else 0),
            "Cache-Control": NO_STORE,
        },
    )


# --- suspension and payments ----------------------------------------------------------------------
def _overview(request: Request, operator: uc.Operator, shop_id: UUID) -> AdminShopOut:
    _invalidate_authz(request, shop_id)  # applies to the shop's next request
    state = request.app.state
    return _shop_out(request, shops_uc.GetShopOverview(state.uow_factory)(operator, shop_id))


@router.post(
    "/admin/shops/{shop_id}/suspension",
    response_model=AdminShopOut,
    summary="Suspend the shop (non_payment: lifted by the next payment; other: only by an admin)",
)
def suspend_shop(
    shop_id: UUID, body: SuspendIn, request: Request, operator: uc.Operator = Depends(_operator)
) -> AdminShopOut:
    state = request.app.state
    billing_uc.SuspendShop(state.uow_factory, state.clock)(
        operator, shop_id, reason=body.reason, note=body.note
    )
    return _overview(request, operator, shop_id)


@router.delete(
    "/admin/shops/{shop_id}/suspension",
    response_model=AdminShopOut,
    summary="Lift the suspension (an expired period still blocks the shop: record a payment)",
)
def reinstate_shop(
    shop_id: UUID, request: Request, operator: uc.Operator = Depends(_operator)
) -> AdminShopOut:
    state = request.app.state
    billing_uc.ReinstateShop(state.uow_factory, state.clock)(operator, shop_id)
    return _overview(request, operator, shop_id)


@router.get("/admin/shops/{shop_id}/payments", response_model=list[PaymentOut], summary="The shop's payments")
def shop_payments(
    shop_id: UUID, request: Request, operator: uc.Operator = Depends(_operator)
) -> list[PaymentOut]:
    payments = billing_uc.ListPayments(request.app.state.uow_factory)(operator, shop_id)
    return [PaymentOut.of(p) for p in payments]


@router.post(
    "/admin/shops/{shop_id}/payments",
    response_model=AdminShopOut,
    status_code=201,
    summary="Record a payment received (cash, transfer, mobile money…): extends the plan, reopens the shop",
)
def record_payment(
    shop_id: UUID, body: RecordPaymentIn, request: Request, operator: uc.Operator = Depends(_operator)
) -> AdminShopOut:
    state = request.app.state
    billing_uc.RecordPayment(state.uow_factory, state.clock)(
        operator,
        shop_id,
        plan=body.plan,
        months=body.months,
        method=body.method,
        amount=body.amount.to_money() if body.amount else None,
        reference=body.reference,
    )
    return _overview(request, operator, shop_id)


def _day(value: date | None, default: date) -> datetime:
    return datetime.combine(value or default, datetime.min.time(), tzinfo=UTC)


@router.get(
    "/admin/earnings",
    response_model=EarningsOut,
    summary="What Gnango received from the shops, per country and currency, VAT split: for tax filings",
    description="`start` and `end` are days (end included); default: the current year. "
    "`format=csv` downloads every payment line as a spreadsheet.",
)
def earnings(
    request: Request,
    start: date | None = None,
    end: date | None = None,
    country: str | None = Query(default=None, max_length=2),
    format: str = Query(default="json", pattern="^(json|csv)$"),
    operator: uc.Operator = Depends(_operator),
) -> Response:
    state = request.app.state
    today = state.clock.now().date()
    begin, until = _day(start, date(today.year, 1, 1)), _day(end, today) + timedelta(days=1)
    report = earnings_uc.GetEarnings(state.uow_factory)(operator, start=begin, end=until, country=country)
    if format == "csv":
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(
            [
                "date",
                "country",
                "shop",
                "plan",
                "months",
                "method",
                "reference",
                "currency",
                "gross",
                "vat",
                "net",
            ]
        )
        for x in report.lines:
            div = 10**x.currency.exponent
            writer.writerow(
                [x.paid_at.date().isoformat(), x.country, x.shop_name, x.plan, x.months, x.method,
                 x.reference or "", x.currency.value, x.gross / div, x.vat / div, x.net / div]
            )  # fmt: skip
        name = f"gnango-earnings-{begin.date()}-{(until - timedelta(days=1)).date()}.csv"
        return Response(
            out.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": NO_STORE},
        )
    body = EarningsOut(
        start=report.start,
        end=report.end,
        totals=[
            CountryEarningOut(
                vat_rate=t.vat_rate,
                **{k: getattr(t, k) for k in ("country", "currency", "payments", "gross", "vat", "net")},
            )
            for t in report.totals
        ],
        lines=[EarningLineOut(**x.__dict__) for x in report.lines],
    )
    return Response(
        body.model_dump_json(), media_type="application/json", headers={"Cache-Control": NO_STORE}
    )
