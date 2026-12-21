"""account-service API v1."""

from __future__ import annotations

import json
from uuid import UUID

from fastapi import BackgroundTasks, Depends, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from gnango_kernel.errors import PermissionDenied
from gnango_kernel.markets import SUPPORTED_COUNTRIES, country_profile
from gnango_kernel.permissions import Actor, Permission
from gnango_web.auth import Claims, current_claims, require
from gnango_web.cache import Cache
from gnango_web.http_cache import NO_STORE, REVALIDATE, conditional_json, expected_version, strong_etag
from gnango_web.schemas import MoneyModel
from gnango_web.versioning import api_router

from account.application import billing as billing_uc
from account.application import portfolio as portfolio_uc
from account.application import use_cases as uc
from account.domain.portfolio_link import LinkState
from account.infrastructure.portfolio_content import DATA as PORTFOLIO_DATA
from account.infrastructure.portfolio_content import I18N as PORTFOLIO_I18N
from account.interfaces.api.schemas import (
    AuthzOut,
    BillingOut,
    ClientConfigOut,
    CountryOut,
    InvitationIn,
    InvitationOut,
    MemberOut,
    MemberPatchIn,
    MembershipOut,
    MeOut,
    PaymentOut,
    PayoutAccountIn,
    PayPalConnectOut,
    PayPalStatusOut,
    PlanPriceOut,
    PortfolioOut,
    SandboxOutcomeIn,
    ShopCreateIn,
    ShopOut,
    ShopPatchIn,
    StartPaymentIn,
    StripeOnboardingOut,
    StripeStatusOut,
    SubscriptionOut,
)

router = api_router("v1", tags=["account"])
AUTHZ_TTL_SECONDS = 60


def _uow(request: Request):  # type: ignore[no-untyped-def]
    return request.app.state.uow_factory


def _cache(request: Request) -> Cache:
    return request.app.state.cache


def _shop_response(request: Request, shop, status_code: int = 200, headers=None) -> Response:  # type: ignore[no-untyped-def]
    return conditional_json(
        request,
        ShopOut.of(shop),
        etag=strong_etag(shop.version),
        cache_control=REVALIDATE,
        status_code=status_code,
        headers=headers,
    )


def _invalidate_authz(request: Request, shop_id: UUID) -> None:
    _cache(request).delete_prefix(f"authz:{shop_id}:")


@router.get("/me", response_model=MeOut, summary="Current user and the shops they belong to")
def me(request: Request, claims: Claims = Depends(current_claims)) -> MeOut:
    shops = uc.ListMyShops(_uow(request))(claims.subject)
    return MeOut(
        user_id=claims.subject,
        email=claims.email,
        name=claims.name,
        is_admin=claims.is_admin,
        shops=[
            MembershipOut(shop_id=s.id, name=s.name, role=r, market=s.market, currency=s.currency)
            for s, r in shops
        ],
    )


@router.post("/shops", status_code=201, response_model=ShopOut, summary="Create a shop; you become its owner")
def create_shop(body: ShopCreateIn, request: Request, claims: Claims = Depends(current_claims)) -> Response:
    if not (request.app.state.settings.self_service_shops or claims.is_admin):
        raise PermissionDenied("shops are opened by Gnango: ask for an invitation")
    if not claims.email:
        raise PermissionDenied("your account has no verified email")
    shop = uc.CreateShop(_uow(request), request.app.state.clock)(
        user_id=claims.subject,
        email=claims.email,
        name=body.name,
        country=body.country,
        currency=body.currency,
    )
    return _shop_response(request, shop, 201, {"Location": "/api/v1/shop", "Cache-Control": NO_STORE})


@router.get("/shop", response_model=ShopOut, summary="Active shop profile")
def get_shop(request: Request, actor: Actor = Depends(require(Permission.SHOP_SETTINGS_READ))) -> Response:
    return _shop_response(request, uc.GetShop(_uow(request))(actor))


@router.patch("/shop", response_model=ShopOut, summary="Update the shop profile (requires If-Match)")
def patch_shop(
    body: ShopPatchIn, request: Request, actor: Actor = Depends(require(Permission.SHOP_SETTINGS_WRITE))
) -> Response:
    shop = uc.UpdateShop(_uow(request))(
        actor, expected_version=expected_version(request), **body.model_dump(exclude_unset=True)
    )
    return _shop_response(request, shop)


@router.get(
    "/shop/subscription", response_model=SubscriptionOut, summary="The shop's plan, period and features"
)
def shop_subscription(
    request: Request, actor: Actor = Depends(require(Permission.SHOP_SETTINGS_READ))
) -> SubscriptionOut:
    subscription = uc.GetMySubscription(_uow(request))(actor)
    return SubscriptionOut.of(subscription, request.app.state.clock.now())


@router.put(
    "/shop/payout-account",
    response_model=SubscriptionOut,
    summary="Owner: the account the shop is paid on (SPI or Stripe by market); requires If-Match",
    description="Online payments stay off until an owner confirms from the emailed link.",
)
def put_payout_account(
    body: PayoutAccountIn, request: Request, actor: Actor = Depends(require(Permission.PAYOUTS_MANAGE))
) -> SubscriptionOut:
    subscription = uc.SubmitPayoutAccount(
        _uow(request),
        request.app.state.clock,
        request.app.state.mailer,
        request.app.state.settings.web_app_url,
    )(actor, account_id=body.account_id, expected_version=expected_version(request))
    return SubscriptionOut.of(subscription, request.app.state.clock.now())


@router.post(
    "/shop/paypal/connect",
    response_model=PayPalConnectOut,
    summary="Owner: connect the shop's PayPal business account. Returns PayPal's sign-up page",
)
def start_paypal_connect(
    request: Request, actor: Actor = Depends(require(Permission.PAYOUTS_MANAGE))
) -> PayPalConnectOut:
    state = request.app.state
    return PayPalConnectOut(
        url=uc.StartPayPalConnect(_uow(request), state.paypal_connect, state.settings.web_app_url)(actor)
    )


@router.post(
    "/shop/paypal/connect/check",
    response_model=PayPalStatusOut,
    summary="Owner: back from PayPal: payments are confirmed automatically once the account is ready",
)
def check_paypal_connect(
    request: Request, actor: Actor = Depends(require(Permission.PAYOUTS_MANAGE))
) -> PayPalStatusOut:
    ready, shop = uc.FinishPayPalConnect(_uow(request), request.app.state.paypal_connect)(actor)
    return PayPalStatusOut(ready=ready, connected=bool(shop.manual_payments.get("paypal_merchant_id")))


@router.delete(
    "/shop/paypal/connect", status_code=204, summary="Owner: disconnect PayPal (payments go back to manual)"
)
def disconnect_paypal(
    request: Request, actor: Actor = Depends(require(Permission.PAYOUTS_MANAGE))
) -> Response:
    uc.DisconnectPayPal(_uow(request))(actor)
    return Response(status_code=204)


@router.post(
    "/shop/stripe/onboarding",
    response_model=StripeOnboardingOut,
    summary="Owner: start taking card payments. Creates the shop's Stripe account and returns Stripe's form",
)
def start_stripe_onboarding(
    request: Request, actor: Actor = Depends(require(Permission.PAYOUTS_MANAGE))
) -> StripeOnboardingOut:
    state = request.app.state
    url = uc.StartStripeOnboarding(
        _uow(request), state.stripe_connect, state.clock, state.settings.web_app_url
    )(actor)
    return StripeOnboardingOut(url=url)


@router.post(
    "/shop/stripe/onboarding/check",
    response_model=StripeStatusOut,
    summary="Owner: back from Stripe's form: card payments turn on once Stripe says the account is ready",
)
def check_stripe_onboarding(
    request: Request, actor: Actor = Depends(require(Permission.PAYOUTS_MANAGE))
) -> StripeStatusOut:
    state = request.app.state
    ready, subscription = uc.FinishStripeOnboarding(_uow(request), state.stripe_connect, state.clock)(actor)
    return StripeStatusOut(ready=ready, subscription=SubscriptionOut.of(subscription, state.clock.now()))


@router.post(
    "/meta/payout-confirmations/{token}",
    response_model=SubscriptionOut,
    summary="Open the emailed link: the shop's new payout account becomes active (public, once, 24 h)",
    tags=["meta"],
)
def confirm_payout_account(token: str, request: Request) -> SubscriptionOut:
    subscription = uc.ConfirmPayoutAccount(_uow(request), request.app.state.clock)(token)
    return SubscriptionOut.of(subscription, request.app.state.clock.now())


@router.get("/members", response_model=list[MemberOut], summary="Shop members")
def list_members(
    request: Request, actor: Actor = Depends(require(Permission.MEMBERS_MANAGE))
) -> list[MemberOut]:
    shop = uc.GetShop(_uow(request))(actor)
    return [MemberOut(user_id=m.user_id, email=m.email, role=m.role, active=m.active) for m in shop.members]


@router.patch(
    "/members/{user_id}", response_model=list[MemberOut], summary="Change a member's role or deactivate"
)
def patch_member(
    user_id: UUID,
    body: MemberPatchIn,
    request: Request,
    actor: Actor = Depends(require(Permission.MEMBERS_MANAGE)),
) -> list[MemberOut]:
    shop = uc.ChangeMember(_uow(request))(actor, user_id, role=body.role, active=body.active)
    _invalidate_authz(request, actor.shop_id)
    return [MemberOut(user_id=m.user_id, email=m.email, role=m.role, active=m.active) for m in shop.members]


@router.post("/invitations", status_code=201, response_model=InvitationOut, summary="Invite someone by email")
def invite(
    body: InvitationIn,
    request: Request,
    background: BackgroundTasks,
    actor: Actor = Depends(require(Permission.MEMBERS_MANAGE)),
) -> JSONResponse:
    settings = request.app.state.settings
    mailer = request.app.state.mailer
    invitation = uc.InviteMember(_uow(request), request.app.state.clock, settings.invitation_ttl_days)(
        actor, email=body.email, role=body.role
    )
    link = f"{settings.web_app_url}/invitations/{invitation.token}"
    if mailer.enabled:
        shop = uc.GetShop(_uow(request))(actor)
        background.add_task(
            mailer.send_invitation,
            to=invitation.email,
            shop_name=shop.name,
            role=invitation.role.value,
            link=link,
            language=shop.languages[0],
            expires_in_days=settings.invitation_ttl_days,
        )
    out = InvitationOut.of(invitation, link)
    out.emailed = bool(mailer.enabled)
    return JSONResponse(
        json.loads(out.model_dump_json()),
        status_code=201,
        headers={"Location": f"/api/v1/invitations/{invitation.id}", "Cache-Control": NO_STORE},
        background=background,
    )


@router.get("/invitations", response_model=list[InvitationOut], summary="Pending invitations")
def list_invitations(
    request: Request, actor: Actor = Depends(require(Permission.MEMBERS_MANAGE))
) -> list[InvitationOut]:
    return [InvitationOut.of(i) for i in uc.ListInvitations(_uow(request))(actor)]


@router.delete("/invitations/{invitation_id}", status_code=204, summary="Revoke a pending invitation")
def revoke_invitation(
    invitation_id: UUID, request: Request, actor: Actor = Depends(require(Permission.MEMBERS_MANAGE))
) -> Response:
    uc.RevokeInvitation(_uow(request))(actor, invitation_id)
    return Response(status_code=204)


@router.post(
    "/invitations/{token}/accept", response_model=MembershipOut, summary="Join a shop from an invitation"
)
def accept_invitation(
    token: str, request: Request, claims: Claims = Depends(current_claims)
) -> MembershipOut:
    shop, role = uc.AcceptInvitation(_uow(request), request.app.state.clock)(
        token=token, user_id=claims.subject, email=claims.email or "", email_verified=claims.email_verified
    )
    _invalidate_authz(request, shop.id)
    return MembershipOut(
        shop_id=shop.id, name=shop.name, role=role, market=shop.market, currency=shop.currency
    )


@router.get(
    "/authz",
    response_model=AuthzOut,
    summary="Gateway forward-auth: resolve X-Shop-Id to a role",
    description=(
        "With `X-Forwarded-Uri` / `X-Forwarded-Method` (sent by the gateway), a blocked shop (plan expired "
        "or suspended) is refused with 403 SHOP_SUSPENDED except for its billing. Without them (the apps "
        "asking about their own context) the decision is returned with `blocked: true`."
    ),
)
def authz(
    request: Request,
    x_shop_id: UUID = Header(alias="X-Shop-Id"),
    forwarded_uri: str | None = Header(default=None, alias="X-Forwarded-Uri"),
    forwarded_method: str = Header(default="GET", alias="X-Forwarded-Method"),
    claims: Claims = Depends(current_claims),
) -> JSONResponse:
    key = f"authz:{x_shop_id}:{claims.subject}"
    cache = _cache(request)
    if (cached := cache.get(key)) is not None:
        body = json.loads(cached)
    else:
        decision = uc.Authorize(_uow(request), request.app.state.clock)(
            user_id=claims.subject, shop_id=x_shop_id
        )
        body = json.loads(
            AuthzOut(
                user_id=decision.user_id,
                shop_id=decision.shop_id,
                role=decision.role,
                permissions=sorted(p.value for p in decision.permissions),
                plan=decision.plan,
                status=decision.status,
                blocked=decision.blocked,
                features=sorted(decision.features),
            ).model_dump_json()
        )
        cache.set(key, json.dumps(body), AUTHZ_TTL_SECONDS)
    if (
        body.get("blocked")
        and forwarded_uri
        and not uc.reachable_when_blocked(forwarded_method, forwarded_uri)
    ):
        raise uc.ShopSuspended(
            "this shop is suspended: renew its plan to use it again"
            if body.get("status") != "suspended"
            else "this shop has been suspended by Gnango"
        )
    return JSONResponse(
        body,
        headers={
            "X-Gnango-Shop-Id": body["shop_id"],
            "X-Gnango-Role": body["role"],
            "Cache-Control": NO_STORE,
        },
    )


@router.get(
    "/meta/client-config",
    response_model=ClientConfigOut,
    summary="Versions supported by the API",
    tags=["meta"],
)
def client_config(request: Request) -> JSONResponse:
    out = ClientConfigOut(
        api_versions=["v1"], min_supported_app_version=request.app.state.settings.min_supported_app_version
    )
    return JSONResponse(out.model_dump(), headers={"Cache-Control": "public, max-age=300"})


@router.get(
    "/meta/countries",
    response_model=list[CountryOut],
    summary="Countries a shop can be opened in, with the currency, VAT and payout provider each implies",
    tags=["meta"],
)
def countries() -> JSONResponse:
    body = [CountryOut.of(country_profile(c)).model_dump(mode="json") for c in SUPPORTED_COUNTRIES]
    return JSONResponse(body, headers={"Cache-Control": "public, max-age=3600"})


@router.get(
    "/meta/portfolio",
    response_model=PortfolioOut,
    summary="The private portfolio, for whoever holds a valid link (24 h)",
    tags=["meta"],
    responses={404: {"description": "unknown link"}, 410: {"description": "expired link"}},
)
def portfolio(request: Request, token: str = Query(default="", max_length=200)) -> JSONResponse:
    state = request.app.state
    headers = {"Cache-Control": NO_STORE, "X-Robots-Tag": "noindex, nofollow"}
    verdict = portfolio_uc.CheckPortfolioLink(state.settings.portfolio_secret, state.clock)(token)
    if verdict is not LinkState.VALID:
        expired = verdict is LinkState.EXPIRED
        return JSONResponse(
            {
                "type": "https://docs.gnango.app/problems/portfolio-link",
                "title": "Link expired" if expired else "Link not found",
                "status": 410 if expired else 404,
                "code": "LINK_EXPIRED" if expired else "LINK_INVALID",
            },
            status_code=410 if expired else 404,
            media_type="application/problem+json",
            headers=headers,
        )
    s = state.settings
    data = {
        **PORTFOLIO_DATA,
        "name": s.portfolio_name,
        "email": s.portfolio_email,
        "calendly": s.portfolio_calendly_url,
    }
    return JSONResponse({"i18n": PORTFOLIO_I18N, "data": data}, headers=headers)


# --- billing (owners) ---------------------------------------------------------------------------------------
def _gateway(request: Request):  # type: ignore[no-untyped-def]
    return request.app.state.payment_gateway


@router.get(
    "/shop/billing", response_model=BillingOut, summary="Owner: plan, prices and payments of the shop"
)
def shop_billing(request: Request, actor: Actor = Depends(require(Permission.BILLING_MANAGE))) -> BillingOut:
    billing = billing_uc.GetBilling(_uow(request), _gateway(request))(actor)
    return BillingOut(
        subscription=SubscriptionOut.of(billing.subscription, request.app.state.clock.now()),
        method=billing.method,
        online=billing.online,
        prices=[
            PlanPriceOut(plan=plan, monthly=MoneyModel(amount=m.amount_minor, currency=m.currency))
            for plan, m in billing.prices.items()
        ],
        payments=[PaymentOut.of(p) for p in billing.payments],
    )


@router.post(
    "/shop/billing/payments",
    response_model=PaymentOut,
    status_code=201,
    summary="Owner: pay the plan online (SPI in the UEMOA, Stripe elsewhere); open `checkout_url`",
)
def start_payment(
    body: StartPaymentIn, request: Request, actor: Actor = Depends(require(Permission.BILLING_MANAGE))
) -> PaymentOut:
    payment = billing_uc.StartOnlinePayment(_uow(request), _gateway(request), request.app.state.clock)(
        actor, plan=body.plan, months=body.months
    )
    return PaymentOut.of(payment)


@router.post(
    "/shop/billing/sandbox/{payment_id}",
    response_model=PaymentOut,
    summary="Dev only: the sandbox checkout reports the payment as paid or failed",
)
def sandbox_outcome(
    payment_id: UUID,
    body: SandboxOutcomeIn,
    request: Request,
    actor: Actor = Depends(require(Permission.BILLING_MANAGE)),
) -> PaymentOut:
    confirm = billing_uc.ConfirmPayment(_uow(request), request.app.state.clock)
    payment = billing_uc.SandboxOutcome(confirm, bool(request.app.state.settings.payments_sandbox))(
        actor, payment_id, paid=body.paid
    )
    _invalidate_authz(request, actor.shop_id)  # the shop reopens on its next request
    return PaymentOut.of(payment)
