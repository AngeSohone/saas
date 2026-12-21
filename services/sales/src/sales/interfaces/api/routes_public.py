"""Public endpoints, without sign-in: the payment page behind the links posted on social networks, the
order's status, the dev sandbox checkout and receipts.

Orders and receipts are reached by an unguessable token, never by id. A public order holds at most 20 units
for 20 minutes; the gateway also rate-limits these routes per client address (docs/architecture/api.md).
"""

from __future__ import annotations

import hmac
import html
import io
import json
from typing import Any
from urllib.parse import urlencode
from uuid import UUID

import segno
from fastapi import Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.encoders import jsonable_encoder
from fastapi.responses import HTMLResponse, JSONResponse
from gnango_kernel.errors import NotFound
from gnango_web.http_cache import NO_STORE
from gnango_web.idempotency import IdempotencyGuard, idempotency_key
from gnango_web.versioning import api_router

from sales.application import orders as od
from sales.application import reviews as rv
from sales.application.paypal_events import HandlePayPalEvent
from sales.application.spi_events import HandleSpiNotification
from sales.application.stripe_events import HandleStripeEvent
from sales.application.whatsapp_consent import HandleWhatsAppReplies
from sales.domain.model import PaymentMethod
from sales.infrastructure import spi, whatsapp
from sales.infrastructure.stripe import verify_signature
from sales.interfaces.api.schemas import (
    CatalogOut,
    CourierOut,
    DeliveredIn,
    PayIn,
    PaymentOut,
    PlaceOrderIn,
    ProductReviewsOut,
    PublicOrderOut,
    ReceiptOut,
    ReviewFormOut,
    ReviewIn,
    ReviewOut,
    SaleOut,
    SandboxIn,
    ShopPublicOut,
    ShopRefOut,
    StorefrontOut,
)

router = api_router("v1", tags=["public"])
PUBLIC_SHORT = "public, max-age=30"


def _uow(request: Request) -> Any:
    return request.app.state.uow_factory


def _clock(request: Request) -> Any:
    return request.app.state.clock


def _gateway(request: Request) -> Any:
    return request.app.state.gateway


def _json(content: Any, status_code: int = 200, cache: str = NO_STORE) -> JSONResponse:
    return JSONResponse(jsonable_encoder(content), status_code=status_code, headers={"Cache-Control": cache})


def _order(request: Request, token: str) -> PublicOrderOut:
    view = od.GetPublicOrder(_uow(request), _gateway(request), _clock(request))(token)
    return PublicOrderOut.of(view, _clock(request).now())


@router.get(
    "/public/shops/{shop_id}/products/{product_id}",
    response_model=StorefrontOut,
    summary="The payment page of a product: variants, prices, availability, payment methods",
)
def storefront(shop_id: UUID, product_id: UUID, request: Request) -> Response:
    page = od.GetStorefront(_uow(request), _gateway(request), _clock(request))(shop_id, product_id)
    return _json(StorefrontOut.of(page), cache=PUBLIC_SHORT)


@router.post(
    "/public/shops/{shop_id}/orders",
    status_code=201,
    response_model=PublicOrderOut,
    summary="Place an order (requires Idempotency-Key); then poll it until the stock is held",
)
def place_order(shop_id: UUID, body: PlaceOrderIn, request: Request) -> Response:
    with IdempotencyGuard(
        request.app.state.cache, "sales.public.order", shop_id, idempotency_key(request)
    ) as guard:
        if (replay := guard.replay()) is not None:
            return replay
        order = od.PlaceOrder(_uow(request), _gateway(request), _clock(request))(
            shop_id,
            variant_id=body.variant_id,
            quantity=body.quantity,
            items=[(x.variant_id, x.quantity) for x in body.lines] if body.lines else None,
            phone=body.phone,
            name=body.name,
            channel=body.channel,
            social_handle=body.social_handle,
            campaign_id=body.campaign_id,
            whatsapp_consent=body.whatsapp_consent,
            delivery=body.delivery.to_domain(),
            delivery_option=body.delivery_option,
            pay_on_delivery=body.pay_on_delivery,
            email=body.email,
            language=body.language,
        )
        return guard.remember(_json(_order(request, order.token), status_code=201))


@router.get(
    "/public/orders/{token}", response_model=PublicOrderOut, summary="An order's status (poll while placed)"
)
def public_order(token: str, request: Request) -> Response:
    return _json(_order(request, token))


@router.post(
    "/public/orders/{token}/payments",
    status_code=201,
    response_model=PaymentOut,
    summary="Start paying online: returns where to pay (checkout_url); paying again reuses the pending one",
)
def start_payment(token: str, body: PayIn, request: Request) -> Response:
    payment = od.StartPayment(
        _uow(request), _gateway(request), _clock(request), request.app.state.settings.web_app_url
    )(token, body.method)
    return _json(PaymentOut.of(payment), status_code=201)


@router.get(
    "/public/share/{shop_id}/{product_id}",
    summary="The link to post in a chat group: a preview card (image, name, price), then the payment page",
    response_class=HTMLResponse,
    responses={200: {"content": {"text/html": {}}}},
)
def share_page(
    shop_id: UUID,
    product_id: UUID,
    request: Request,
    v: UUID | None = None,
    c: UUID | None = None,
    ch: str | None = Query(default=None, pattern="^(facebook|instagram|whatsapp|tiktok|web|other)$"),
) -> Response:
    """Chat apps build their link preview from the page's Open Graph tags without running scripts, and a
    single-page app has none: this page carries them, then sends the person to the payment page."""
    page = od.GetStorefront(_uow(request), _gateway(request), _clock(request))(shop_id, product_id)
    query = urlencode({k: str(val) for k, val in (("v", v), ("c", c), ("ch", ch)) if val})
    web = request.app.state.settings.web_app_url.rstrip("/")
    target = f"{web}/p/{shop_id}/{product_id}" + (f"?{query}" if query else "")
    prices = [x.price for x in page.variants if x.price is not None]
    price = min(prices, key=lambda m: m.amount_minor) if prices else None
    price_text = f"{price.to_decimal():,.{price.currency.exponent}f}".replace(",", " ") if price else ""
    e = html.escape
    title = f"{page.product.name} · {price_text} {price.currency.value}" if price else page.product.name
    about = (page.product.description or "").strip()[:160] or page.shop.name
    tags = [
        ("og:type", "product"),
        ("og:site_name", page.shop.name),
        ("og:title", title),
        ("og:description", f"{page.shop.name} · {about}" if page.product.description else about),
        ("og:url", str(request.url)),
    ]
    if page.product.images:
        tags.append(("og:image", page.product.images[0]))
    if price:
        tags += [("product:price:amount", f"{price.to_decimal():.{price.currency.exponent}f}"),
                 ("product:price:currency", price.currency.value)]  # fmt: skip
    meta = "\n".join(f'<meta property="{e(k)}" content="{e(val, quote=True)}">' for k, val in tags)
    body = (
        f'<!doctype html><html><head><meta charset="utf-8"><title>{e(title)}</title>\n{meta}\n'
        f'<meta name="twitter:card" content="summary_large_image">\n'
        f'<meta http-equiv="refresh" content="0;url={e(target, quote=True)}"></head>'
        f'<body><a href="{e(target, quote=True)}">{e(page.product.name)}</a></body></html>'
    )
    return HTMLResponse(body, headers={"Cache-Control": "public, max-age=300"})


@router.get(
    "/public/payments/{payment_id}/qr.svg",
    summary="The QR code of a pending payment's checkout, to pay from another device",
    response_class=Response,
    responses={200: {"content": {"image/svg+xml": {}}}},
)
def payment_qr(payment_id: UUID, request: Request, t: str = Query(min_length=8, max_length=200)) -> Response:
    target = od.GetPaymentQrTarget(_uow(request))(t, payment_id)
    out = io.BytesIO()
    segno.make(target, error="m", micro=False).save(
        out, kind="svg", scale=8, border=2, xmldecl=False, svgclass=None, lineclass=None
    )
    return Response(out.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


@router.get(
    "/public/shops/{shop_id}/products/{product_id}/qr.svg",
    summary="The QR code of a product's payment page (the customer picks the quantity, then pays)",
    response_class=Response,
    responses={200: {"content": {"image/svg+xml": {}}}},
)
def product_qr(shop_id: UUID, product_id: UUID, request: Request, v: UUID | None = None) -> Response:
    od.GetStorefront(_uow(request), _gateway(request), _clock(request))(
        shop_id, product_id
    )  # 404 if not on sale
    web = request.app.state.settings.web_app_url.rstrip("/")
    target = f"{web}/p/{shop_id}/{product_id}" + (f"?{urlencode({'v': str(v)})}" if v else "")
    out = io.BytesIO()
    segno.make(target, error="m", micro=False).save(
        out, kind="svg", scale=8, border=2, xmldecl=False, svgclass=None, lineclass=None
    )
    return Response(
        out.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=300"}
    )


def catalogue_url(request: Request, shop: Any) -> str:
    """The catalogue's address: the shop's subdomain when subdomains are set up, else <web>/c/<shop id>."""
    settings = request.app.state.settings
    if settings.shop_url_template and shop.slug:
        return str(settings.shop_url_template).replace("{slug}", shop.slug).rstrip("/")
    return f"{settings.web_app_url.rstrip('/')}/c/{shop.shop_id}"


@router.get(
    "/public/shops/by-slug/{slug}",
    response_model=ShopRefOut,
    summary="The shop that has this subdomain (the web app asks it on `<slug>.example.com`)",
)
def shop_by_slug(slug: str, request: Request) -> Response:
    shop = od.ResolveShopSlug(_uow(request))(slug)
    return _json(ShopRefOut(shop_id=shop.shop_id, name=shop.name, slug=shop.slug or slug), cache=PUBLIC_SHORT)


@router.get(
    "/public/shop-domains/ask",
    summary="TLS gate for the gateway: 200 when `domain` is `<slug>.<SHOP_DOMAIN>` of an existing shop",
    include_in_schema=False,
)
def shop_domain_ask(request: Request, domain: str = Query(max_length=253)) -> Response:
    base = (request.app.state.settings.shop_domain or "").strip(".").lower()
    host = domain.strip().lower()
    suffix = f".{base}"
    if not base or not host.endswith(suffix) or "." in host[: -len(suffix)]:
        return Response(status_code=404)
    try:
        od.ResolveShopSlug(_uow(request))(host[: -len(suffix)])
    except NotFound:
        return Response(status_code=404)
    return Response(status_code=200, headers={"Cache-Control": "no-store"})


@router.get(
    "/public/shops/{shop_id}/catalog",
    response_model=CatalogOut,
    summary="The shop's catalogue: products on sale with their lowest price",
)
def catalog(shop_id: UUID, request: Request) -> Response:
    page = od.GetCatalog(_uow(request), _gateway(request), _clock(request))(shop_id)
    return _json(CatalogOut.of(page), cache=PUBLIC_SHORT)


@router.get(
    "/public/shops/{shop_id}/catalog/qr.svg",
    summary="The QR code of the shop's catalogue page",
    response_class=Response,
    responses={200: {"content": {"image/svg+xml": {}}}},
)
def catalog_qr(shop_id: UUID, request: Request) -> Response:
    page = od.GetCatalog(_uow(request), _gateway(request), _clock(request))(shop_id)  # 404 if unknown
    out = io.BytesIO()
    segno.make(catalogue_url(request, page.shop), error="m", micro=False).save(
        out, kind="svg", scale=8, border=2, xmldecl=False, svgclass=None, lineclass=None
    )
    return Response(
        out.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=300"}
    )


@router.get(
    "/public/share/{shop_id}",
    summary="The link to post for the whole catalogue: a preview card, then the catalogue",
    response_class=HTMLResponse,
    responses={200: {"content": {"text/html": {}}}},
)
def catalog_share_page(
    shop_id: UUID,
    request: Request,
    ch: str | None = Query(default=None, pattern="^(facebook|instagram|whatsapp|tiktok|web|other)$"),
) -> Response:
    page = od.GetCatalog(_uow(request), _gateway(request), _clock(request))(shop_id)
    target = catalogue_url(request, page.shop) + (f"?{urlencode({'ch': ch})}" if ch else "")
    names = ", ".join(i.product.name for i in page.items[:4])
    about = f"{len(page.items)} · {names}" if names else page.shop.name
    e = html.escape
    tags = [
        ("og:type", "website"),
        ("og:site_name", page.shop.name),
        ("og:title", page.shop.name),
        ("og:description", about[:200]),
        ("og:url", str(request.url)),
    ]
    image = page.shop.logo or next((i.product.images[0] for i in page.items if i.product.images), None)
    if image:
        tags.append(("og:image", image))
    meta = "\n".join(f'<meta property="{e(k)}" content="{e(val, quote=True)}">' for k, val in tags)
    body = (
        f'<!doctype html><html><head><meta charset="utf-8"><title>{e(page.shop.name)}</title>\n{meta}\n'
        f'<meta name="twitter:card" content="summary_large_image">\n'
        f'<meta http-equiv="refresh" content="0;url={e(target, quote=True)}"></head>'
        f'<body><a href="{e(target, quote=True)}">{e(page.shop.name)}</a></body></html>'
    )
    return HTMLResponse(body, headers={"Cache-Control": "public, max-age=300"})


@router.get(
    "/public/deliveries/{token}",
    response_model=CourierOut,
    summary="The courier's page (payment on delivery): customer contact, address, amount to collect, status",
)
def courier_page(token: str, request: Request) -> Response:
    view = od.GetCourierDelivery(_uow(request), _clock(request))(token)
    return _json(CourierOut.of(view, _clock(request).now()), cache=NO_STORE)


@router.post(
    "/public/deliveries/{token}/delivered",
    response_model=CourierOut,
    summary="The courier hands the order over: `cash: true` when they took the money (paid in cash), "
    "otherwise only an order already paid by SPI is marked delivered",
)
def courier_delivered(token: str, body: DeliveredIn, request: Request) -> Response:
    view = od.ConfirmDelivery(_uow(request), _clock(request))(token, cash=body.cash)
    return _json(CourierOut.of(view, _clock(request).now()), cache=NO_STORE)


@router.get(
    "/public/deliveries/{token}/qr.svg",
    summary="The QR code the customer scans to pay the courier by SPI (their payment page)",
    response_class=Response,
    responses={200: {"content": {"image/svg+xml": {}}}},
)
def courier_qr(token: str, request: Request) -> Response:
    view = od.GetCourierDelivery(_uow(request), _clock(request))(token)
    if not view.order.can_pay(_clock(request).now()):
        raise NotFound("this order is no longer waiting for payment")
    web = request.app.state.settings.web_app_url.rstrip("/")
    out = io.BytesIO()
    segno.make(f"{web}/o/{view.order.token}?pay=1", error="m", micro=False).save(
        out, kind="svg", scale=8, border=2, xmldecl=False, svgclass=None, lineclass=None
    )
    return Response(out.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


@router.get(
    "/public/orders/{token}/qr.svg",
    summary="The QR code of an order's payment page (a vendor shows it; the customer pays on their phone)",
    response_class=Response,
    responses={200: {"content": {"image/svg+xml": {}}}},
)
def order_qr(token: str, request: Request) -> Response:
    view = od.GetPublicOrder(_uow(request), request.app.state.gateway, request.app.state.clock)(token)
    if not view.order.can_pay(request.app.state.clock.now()):
        raise NotFound("this order is no longer waiting for payment")
    web = request.app.state.settings.web_app_url.rstrip("/")
    out = io.BytesIO()
    segno.make(f"{web}/o/{view.order.token}", error="m", micro=False).save(
        out, kind="svg", scale=8, border=2, xmldecl=False, svgclass=None, lineclass=None
    )
    return Response(out.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


@router.post(
    "/public/webhooks/stripe",
    summary="Stripe's webhook (events on connected accounts): signed, never called by the browser",
    include_in_schema=False,
)
async def stripe_webhook(request: Request) -> Response:
    state = request.app.state
    secret = state.settings.stripe_webhook_secret
    if not (secret and secret.get_secret_value()):
        raise NotFound("not found")
    payload = await request.body()
    if len(payload) > 1_000_000 or not verify_signature(
        payload, request.headers.get("stripe-signature", ""), secret.get_secret_value()
    ):
        return JSONResponse({"error": "invalid signature"}, status_code=400)
    try:
        event = json.loads(payload)
    except ValueError:
        return JSONResponse({"error": "invalid payload"}, status_code=400)
    confirm = od.ConfirmPayment(_uow(request), _clock(request))
    outcome = await run_in_threadpool(HandleStripeEvent(_uow(request), confirm), event)
    return JSONResponse({"received": True, "outcome": outcome})


@router.post(
    "/public/webhooks/paypal",
    summary="PayPal's webhook: verified with PayPal itself, never called by the browser",
    include_in_schema=False,
)
async def paypal_webhook(request: Request) -> Response:
    state = request.app.state
    find = getattr(state.gateway, "gateway_for", None)
    paypal = find(PaymentMethod.PAYPAL_CHECKOUT) if find else None
    if paypal is None:
        raise NotFound("not found")
    payload = await request.body()
    if len(payload) > 1_000_000:
        return JSONResponse({"error": "invalid payload"}, status_code=400)
    try:
        event = json.loads(payload)
    except ValueError:
        return JSONResponse({"error": "invalid payload"}, status_code=400)
    if not isinstance(event, dict) or not await run_in_threadpool(
        paypal.verify_webhook, request.headers, event
    ):
        return JSONResponse({"error": "invalid signature"}, status_code=400)
    confirm = od.ConfirmPayment(_uow(request), _clock(request))
    outcome = await run_in_threadpool(HandlePayPalEvent(_uow(request), confirm, paypal.capture), event)
    return JSONResponse({"received": True, "outcome": outcome})


@router.get(
    "/public/webhooks/whatsapp",
    summary="Meta's handshake when the WhatsApp webhook is registered",
    include_in_schema=False,
)
def whatsapp_handshake(
    request: Request,
    mode: str = Query("", alias="hub.mode"),
    token: str = Query("", alias="hub.verify_token"),
    challenge: str = Query("", alias="hub.challenge"),
) -> Response:
    secret = request.app.state.settings.whatsapp_verify_token
    expected = secret.get_secret_value() if secret else ""
    if not expected or mode != "subscribe" or not hmac.compare_digest(token, expected):
        raise NotFound("not found")
    return Response(challenge, media_type="text/plain")


@router.post(
    "/public/webhooks/whatsapp",
    summary="WhatsApp customers' answers (opt-in yes / no, STOP): signed, never called by the browser",
    include_in_schema=False,
)
async def whatsapp_webhook(request: Request) -> Response:
    secret = request.app.state.settings.whatsapp_app_secret
    if not (secret and secret.get_secret_value()):
        raise NotFound("not found")
    payload = await request.body()
    if len(payload) > 1_000_000 or not whatsapp.verify_signature(
        payload, request.headers.get(whatsapp.SIGNATURE_HEADER, ""), secret.get_secret_value()
    ):
        return JSONResponse({"error": "invalid signature"}, status_code=400)
    try:
        body = json.loads(payload)
    except ValueError:
        return JSONResponse({"error": "invalid payload"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"error": "invalid payload"}, status_code=400)
    handle = HandleWhatsAppReplies(_uow(request), _clock(request), whatsapp.parse_replies)
    applied = await run_in_threadpool(handle, body)
    return JSONResponse({"received": True, "applied": applied})


@router.post(
    "/public/webhooks/spi",
    summary="The SPI participant's notification: signed, never called by the browser",
    include_in_schema=False,
)
async def spi_webhook(request: Request) -> Response:
    secret = request.app.state.settings.spi_webhook_secret
    if not (secret and secret.get_secret_value()):
        raise NotFound("not found")
    payload = await request.body()
    if len(payload) > 1_000_000 or not spi.verify_signature(
        payload, request.headers.get(spi.SIGNATURE_HEADER, ""), secret.get_secret_value()
    ):
        return JSONResponse({"error": "invalid signature"}, status_code=400)
    try:
        body = json.loads(payload)
    except ValueError:
        return JSONResponse({"error": "invalid payload"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"error": "invalid payload"}, status_code=400)
    confirm = od.ConfirmPayment(_uow(request), _clock(request))
    handle = HandleSpiNotification(_uow(request), confirm, spi.parse_notification, spi.parse_reference)
    outcome = await run_in_threadpool(handle, body)
    return JSONResponse({"received": True, "outcome": outcome})


@router.post(
    "/public/payments/{payment_id}/sandbox",
    response_model=PaymentOut,
    summary="Dev only: the sandbox checkout answers paid or refused",
)
def sandbox_outcome(payment_id: UUID, body: SandboxIn, request: Request) -> Response:
    if not request.app.state.settings.payments_sandbox:
        raise NotFound("not found")
    confirm = od.ConfirmPayment(_uow(request), _clock(request))
    payment = od.SandboxOutcome(_uow(request), confirm)(body.token, payment_id, paid=body.paid)
    return _json(PaymentOut.of(payment))


@router.get("/public/receipts/{token}", response_model=ReceiptOut, summary="A receipt (shared by link)")
def receipt(token: str, request: Request) -> Response:
    sale, shop = od.GetReceipt(_uow(request))(token)
    out = ReceiptOut(
        shop=ShopPublicOut(
            id=shop.shop_id,
            name=shop.name,
            currency=shop.currency.value if shop.currency else None,
            country=shop.country,
            logo=shop.logo,
        ),
        sale=SaleOut.of(sale, public=True),
    )
    return _json(out)


@router.get(
    "/public/receipts/{token}/pdf",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
    summary="A receipt as PDF",
)
def receipt_pdf(token: str, request: Request) -> Response:
    sale, pdf = od.ReceiptPdf(od.GetReceipt(_uow(request)), request.app.state.receipts)(token)
    return Response(
        pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="recu-{sale.receipt_number}.pdf"',
            "Cache-Control": NO_STORE,
        },
    )


# --- reviews ---------------------------------------------------------------------------------------------
@router.get(
    "/public/orders/{token}/reviews",
    response_model=ReviewFormOut,
    summary="The review page of a paid order: its products, with the customer's reviews (the email's link)",
)
def review_form(token: str, request: Request) -> Response:
    return _json(ReviewFormOut.of(rv.GetReviewForm(_uow(request))(token)))


@router.put(
    "/public/orders/{token}/reviews/{product_id}",
    response_model=ReviewOut,
    summary="Rate a product of a paid order (1 to 5, with a comment); sending again changes the review",
)
def submit_review(token: str, product_id: UUID, body: ReviewIn, request: Request) -> Response:
    review = rv.SubmitReview(_uow(request), _clock(request))(token, product_id, body.rating, body.comment)
    return _json(ReviewOut.of(review))


@router.put(
    "/public/orders/{token}/shop-review",
    response_model=ReviewOut,
    summary="Rate the shop itself after a paid order (1 to 5, with a comment); sending again changes it",
)
def submit_shop_review(token: str, body: ReviewIn, request: Request) -> Response:
    review = rv.SubmitReview(_uow(request), _clock(request))(token, None, body.rating, body.comment)
    return _json(ReviewOut.of(review))


@router.get(
    "/public/shops/{shop_id}/reviews",
    response_model=ProductReviewsOut,
    summary="What customers say about the shop (average and latest reviews)",
)
def shop_reviews(shop_id: UUID, request: Request) -> Response:
    return _json(
        ProductReviewsOut.of(rv.ListProductReviews(_uow(request))(shop_id, shop_id)), cache=PUBLIC_SHORT
    )


@router.get(
    "/public/shops/{shop_id}/products/{product_id}/reviews",
    response_model=ProductReviewsOut,
    summary="What customers say about a product (average and latest reviews)",
)
def product_reviews(shop_id: UUID, product_id: UUID, request: Request) -> Response:
    return _json(
        ProductReviewsOut.of(rv.ListProductReviews(_uow(request))(shop_id, product_id)), cache=PUBLIC_SHORT
    )
