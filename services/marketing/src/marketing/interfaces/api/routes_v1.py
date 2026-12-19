"""Marketing API: campaigns (owners publish), the shop's channels, and admin links to social accounts."""

from __future__ import annotations

from uuid import UUID

from fastapi import Depends, Query, Request, Response
from gnango_kernel.permissions import Actor, Permission
from gnango_web.auth import Claims, current_claims, require
from gnango_web.http_cache import (
    NO_STORE,
    REVALIDATE,
    conditional_json,
    expected_version,
    strong_etag,
    weak_etag,
)
from gnango_web.pagination import Page, decode_cursor, encode_cursor
from gnango_web.versioning import api_router

from marketing.application import social_login as sl
from marketing.application import use_cases as uc
from marketing.domain.model import Channel
from marketing.interfaces.api.schemas import (
    CampaignOut,
    ChannelOut,
    ConnectCallbackIn,
    ConnectIn,
    ConnectOut,
    LinkFromLoginIn,
    LoginAccountsOut,
    PrepareIn,
    PublishIn,
    ShopChannelsIn,
    ShopChannelsOut,
    SocialOptionOut,
    WhatsAppGroupIn,
)

router = api_router("v1", tags=["marketing"])
READ = require(Permission.CATALOG_READ)
PUBLISH = require(Permission.CAMPAIGNS_PUBLISH)


def _uow(request: Request):  # type: ignore[no-untyped-def]
    return request.app.state.uow_factory


def _clock(request: Request):  # type: ignore[no-untyped-def]
    return request.app.state.clock


def _secrets(request: Request):  # type: ignore[no-untyped-def]
    return request.app.state.secrets


def _publishers(request: Request):  # type: ignore[no-untyped-def]
    return request.app.state.publishers


def _logins(request: Request):  # type: ignore[no-untyped-def]
    return request.app.state.social_logins


def _signer(request: Request):  # type: ignore[no-untyped-def]
    return request.app.state.signer


def _sealer(request: Request):  # type: ignore[no-untyped-def]
    return request.app.state.sealer


def _redirect_uri(request: Request) -> str:
    return f"{request.app.state.settings.web_app_url.rstrip('/')}/connect/callback"


def _no_store(model) -> Response:  # type: ignore[no-untyped-def]
    return Response(
        model.model_dump_json(), media_type="application/json", headers={"Cache-Control": NO_STORE}
    )


def _storefront(request: Request) -> str:
    return str(request.app.state.settings.storefront_url)


def _campaign(request: Request, campaign, status_code: int = 200) -> Response:  # type: ignore[no-untyped-def]
    # The ETag is the campaign version (If-Match on publish), but the items follow the products (photos,
    # prices edited since): never stored, so a 304 can't serve stale details.
    return conditional_json(
        request,
        CampaignOut.of(campaign, _storefront(request)),
        etag=strong_etag(campaign.version),
        cache_control=NO_STORE,
        status_code=status_code,
    )


@router.get("/campaigns", response_model=Page[CampaignOut], summary="Campaigns, newest first")
def list_campaigns(
    request: Request,
    actor: Actor = Depends(READ),
    supply_id: UUID | None = Query(None, description="The campaign of this supply (0 or 1 item)"),
    product_id: UUID | None = Query(None, description="This product's own campaign (0 or 1 item)"),
    cursor: str | None = None,
    limit: int = Query(20, ge=1, le=100),
) -> Response:
    items = uc.ListCampaigns(_uow(request))(
        actor, supply_id=supply_id, product_id=product_id, after=decode_cursor(cursor), limit=limit
    )
    single = supply_id or product_id
    next_cursor = encode_cursor(items[-1].id) if len(items) == limit and not single else None
    out = Page[CampaignOut](
        items=[CampaignOut.of(c, _storefront(request)) for c in items], next_cursor=next_cursor
    )
    etag = weak_etag(actor.shop_id, out.model_dump_json())  # content: items follow the products
    return conditional_json(request, out, etag=etag, cache_control=REVALIDATE)


@router.post(
    "/campaigns",
    status_code=201,
    response_model=CampaignOut,
    summary="Owner: prepare a supply's campaign (received before marketing listened) or a product's own "
    "post; returns the existing one if any",
)
def prepare_campaign(body: PrepareIn, request: Request, actor: Actor = Depends(PUBLISH)) -> Response:
    if body.product_id is not None:
        campaign = uc.PrepareProductCampaign(_uow(request), _clock(request))(actor, body.product_id)
    else:
        assert body.supply_id is not None  # PrepareIn validated: one source
        campaign = uc.PrepareCampaign(_uow(request), _clock(request))(
            actor, body.supply_id, [(line.variant_id, line.label, line.quantity) for line in body.lines]
        )
    return _campaign(request, campaign, status_code=201)


@router.get("/campaigns/{campaign_id}", response_model=CampaignOut)
def get_campaign(campaign_id: UUID, request: Request, actor: Actor = Depends(READ)) -> Response:
    return _campaign(request, uc.GetCampaign(_uow(request))(actor, campaign_id))


@router.post(
    "/campaigns/{campaign_id}/publish",
    response_model=CampaignOut,
    summary="Owner: publish the campaign's products on the chosen channels (If-Match: current version)",
)
def publish_campaign(
    campaign_id: UUID, body: PublishIn, request: Request, actor: Actor = Depends(PUBLISH)
) -> Response:
    campaign = uc.PublishCampaign(_uow(request), _clock(request), _publishers(request), _storefront(request))(
        actor, campaign_id, channels=body.channels, expected_version=expected_version(request)
    )
    return _campaign(request, campaign)


@router.get("/shop/channels", response_model=list[ChannelOut], summary="Social channels of the shop")
def shop_channels(request: Request, actor: Actor = Depends(READ)) -> Response:
    states = uc.GetChannels(_uow(request), _publishers(request))(actor)
    out = [ChannelOut.of(s) for s in states]
    return conditional_json(request, out, etag=weak_etag(actor.shop_id, out), cache_control=REVALIDATE)


CHANNELS = require(Permission.CHANNELS_MANAGE)


@router.get(
    "/shop/social-accounts",
    response_model=ShopChannelsOut,
    summary="Owner: the shop's Facebook / WhatsApp catalogues and TikTok Shop, and each channel's state",
)
def own_social_accounts(request: Request, actor: Actor = Depends(CHANNELS)) -> Response:
    return _channels_out(request, uc.GetOwnChannels(_uow(request))(actor))


@router.post(
    "/shop/social-accounts/connect",
    response_model=ConnectOut,
    summary="Owner, step 1: where to send the browser to sign in with Facebook or TikTok",
    description=(
        "The network returns the owner to `<web app>/connect/callback?code=…&state=…`. Nothing about the "
        "network account is trusted until step 2."
    ),
)
def connect_social(body: ConnectIn, request: Request, actor: Actor = Depends(CHANNELS)) -> Response:
    url = sl.StartSocialLogin(_logins(request), _signer(request), _redirect_uri(request))(
        actor, body.provider.value
    )
    return _no_store(ConnectOut(authorize_url=url))


@router.post(
    "/shop/social-accounts/connect/callback",
    response_model=LoginAccountsOut,
    summary="Owner, step 2: the network's code; lists the catalogues / shops the owner administers",
)
def connect_social_callback(
    body: ConnectCallbackIn, request: Request, actor: Actor = Depends(CHANNELS)
) -> Response:
    found = sl.CompleteSocialLogin(
        _logins(request), _signer(request), _sealer(request), _redirect_uri(request)
    )(actor, code=body.code, state=body.state)
    return _no_store(
        LoginAccountsOut(
            provider=found.provider,  # type: ignore[arg-type]
            ticket=found.ticket,
            options=[SocialOptionOut(**vars(o) | {"channels": list(o.channels)}) for o in found.options],
        )
    )


@router.post(
    "/shop/social-accounts/link",
    response_model=ShopChannelsOut,
    summary="Owner, step 3: link one of those accounts to the shop's channels (If-Match: current version)",
    description=(
        "Only an account listed by step 2 can be linked, and only for the channels it can feed. One Gnango "
        "shop per account (`409 SOCIAL_ACCOUNT_TAKEN`)."
    ),
)
def link_social(body: LinkFromLoginIn, request: Request, actor: Actor = Depends(CHANNELS)) -> Response:
    linked = sl.LinkFromLogin(
        _uow(request),
        _signer(request),
        _sealer(request),
        _logins(request),
        _secrets(request),
        _clock(request),
    )(
        actor,
        ticket=body.ticket,
        account_id=body.account_id,
        channels=body.channels,
        expected_version=expected_version(request),
    )
    return _channels_out(request, linked.shop, sharing=linked.sharing)


@router.put(
    "/shop/whatsapp-group",
    response_model=ShopChannelsOut,
    summary="Owner: set the WhatsApp group (invite link) used to test posts; empty clears it",
)
def set_whatsapp_group(body: WhatsAppGroupIn, request: Request, actor: Actor = Depends(CHANNELS)) -> Response:
    return _channels_out(request, sl.SetWhatsAppGroup(_uow(request))(actor, body.link))


@router.delete(
    "/shop/social-accounts/{channel}",
    response_model=ShopChannelsOut,
    summary="Owner: unlink a channel (If-Match: current version)",
)
def unlink_social(channel: Channel, request: Request, actor: Actor = Depends(CHANNELS)) -> Response:
    shop = sl.UnlinkChannel(_uow(request))(actor, channel, expected_version=expected_version(request))
    return _channels_out(request, shop)


# --- platform admin ---------------------------------------------------------------------------------------
def _operator(claims: Claims = Depends(current_claims)) -> uc.Operator:
    return uc.Operator(user_id=claims.subject, is_admin=claims.is_admin)


def _channels_out(request: Request, shop, sharing: str | None = None) -> Response:  # type: ignore[no-untyped-def]
    out = ShopChannelsOut.of(shop, uc.channel_states(shop, _publishers(request)))
    out.sharing = sharing
    return Response(
        out.model_dump_json(),
        media_type="application/json",
        headers={"ETag": strong_etag(shop.version), "Cache-Control": NO_STORE},
    )


@router.get(
    "/admin/shops/{shop_id}/channels",
    response_model=ShopChannelsOut,
    tags=["admin"],
    summary="Admin: the shop's social accounts (catalogue and shop ids)",
)
def admin_shop_channels(
    shop_id: UUID, request: Request, operator: uc.Operator = Depends(_operator)
) -> Response:
    return _channels_out(request, uc.GetShopChannels(_uow(request))(operator, shop_id))


@router.put(
    "/admin/shops/{shop_id}/channels",
    response_model=ShopChannelsOut,
    tags=["admin"],
    summary="Admin: link the shop's Meta catalogues and TikTok Shop (Gnango's platform credentials publish)",
)
def admin_link_channels(
    shop_id: UUID, body: ShopChannelsIn, request: Request, operator: uc.Operator = Depends(_operator)
) -> Response:
    shop = uc.LinkShopChannels(_uow(request), _secrets(request))(
        operator,
        shop_id,
        facebook_catalog_id=body.facebook_catalog_id,
        whatsapp_catalog_id=body.whatsapp_catalog_id,
        tiktok_shop_id=body.tiktok_shop_id,
        whatsapp_channel_id=body.whatsapp_channel_id,
        social_profiles=body.social_profiles,
        meta_access_token=body.meta_access_token,
    )
    return _channels_out(request, shop)
