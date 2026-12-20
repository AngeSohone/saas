"""Sales back office: the customer book, orders, payments, sales (with their receipts), sales in the shop."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import UUID

from fastapi import Depends, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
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
from gnango_web.idempotency import IdempotencyGuard, idempotency_key
from gnango_web.pagination import Page, decode_cursor, encode_cursor
from gnango_web.versioning import api_router

from sales.application import admin_customers as ac
from sales.application import analytics as an
from sales.application import customers as cu
from sales.application import expenses as ex
from sales.application import news as nw
from sales.application import orders as od
from sales.application import reviews as rv
from sales.application import whatsapp_consent as wc
from sales.domain.model import Channel, OrderStatus, PaymentStatus
from sales.interfaces.api.schemas import (
    AdminCustomerDetailOut,
    AdminCustomerOut,
    AnalyticsOut,
    CancelIn,
    CourierIn,
    CustomerIn,
    CustomerOut,
    CustomerUpdateIn,
    CustomerZonesOut,
    ExpenseIn,
    ExpenseOut,
    MonthlyReportOut,
    NewsAudienceOut,
    NewsIn,
    NewsOut,
    OrderDetailOut,
    OrderOut,
    PaymentOut,
    ReviewHideIn,
    ReviewHideOut,
    SaleOut,
    ShipmentIn,
    ShopCheckoutIn,
    ShopCheckoutOut,
    ShopReviewOut,
    ShopSaleIn,
    WhatsAppConsentIn,
)

router = api_router("v1")
READ = require(Permission.SALES_READ)


def _uow(request: Request) -> Any:
    return request.app.state.uow_factory


def _clock(request: Request) -> Any:
    return request.app.state.clock


def _page(request: Request, actor: Actor, items: list[Any], limit: int, out: Any) -> Response:
    page = Page[out](
        items=[out.of(x) for x in items],
        next_cursor=encode_cursor(items[-1].id) if len(items) == limit else None,
    )
    etag = weak_etag(actor.shop_id, page.model_dump_json())
    return conditional_json(request, page, etag=etag, cache_control=REVALIDATE)


# --- customers -------------------------------------------------------------------------------------------
@router.get("/customers", response_model=Page[CustomerOut], tags=["customers"], summary="The customer book")
def list_customers(
    request: Request,
    actor: Actor = Depends(require(Permission.CUSTOMERS_READ)),
    q: str | None = Query(
        None, max_length=100, description="Name, phone number (any format) or social account"
    ),
    cursor: str | None = None,
    limit: int = Query(20, ge=1, le=100),
) -> Response:
    items = cu.ListCustomers(_uow(request))(actor, q=q, after=decode_cursor(cursor), limit=limit)
    return _page(request, actor, items, limit, CustomerOut)


@router.post("/customers", status_code=201, response_model=CustomerOut, tags=["customers"])
def create_customer(
    body: CustomerIn, request: Request, actor: Actor = Depends(require(Permission.CUSTOMERS_WRITE))
) -> Response:
    customer = cu.CreateCustomer(_uow(request), _clock(request))(
        actor,
        phone=body.phone,
        name=body.name,
        email=body.email,
        socials=body.socials.model_dump(),
        notes=body.notes,
    )
    return conditional_json(
        request,
        CustomerOut.of(customer),
        etag=strong_etag(customer.version),
        cache_control=NO_STORE,
        status_code=201,
    )


@router.put(
    "/customers/{customer_id}/whatsapp-consent",
    response_model=CustomerOut,
    tags=["customers"],
    summary="Record that the customer agreed to WhatsApp news (or stopped)",
)
def set_whatsapp_consent(
    customer_id: UUID,
    body: WhatsAppConsentIn,
    request: Request,
    actor: Actor = Depends(require(Permission.CUSTOMERS_WRITE)),
) -> Response:
    customer = wc.SetWhatsAppConsent(_uow(request), _clock(request))(actor, customer_id, granted=body.granted)
    return conditional_json(
        request, CustomerOut.of(customer), etag=strong_etag(customer.version), cache_control=NO_STORE
    )


@router.post(
    "/customers/{customer_id}/whatsapp-consent/request",
    response_model=CustomerOut,
    tags=["customers"],
    summary="Send the customer the opt-in message (a template approved by Meta); they answer on WhatsApp",
)
def request_whatsapp_consent(
    customer_id: UUID, request: Request, actor: Actor = Depends(require(Permission.CUSTOMERS_WRITE))
) -> Response:
    customer = wc.RequestWhatsAppConsent(_uow(request), _clock(request), request.app.state.messenger)(
        actor, customer_id
    )
    return conditional_json(
        request, CustomerOut.of(customer), etag=strong_etag(customer.version), cache_control=NO_STORE
    )


@router.get(
    "/whatsapp/news/audience",
    response_model=NewsAudienceOut,
    tags=["customers"],
    summary="How many customers would receive a WhatsApp announcement (those who agreed)",
)
def news_audience(
    request: Request, actor: Actor = Depends(require(Permission.CAMPAIGNS_PUBLISH))
) -> Response:
    count = nw.CountNewsAudience(_uow(request))(actor)
    return JSONResponse(
        jsonable_encoder(NewsAudienceOut(audience=count)), headers={"Cache-Control": NO_STORE}
    )


@router.post(
    "/whatsapp/news",
    response_model=NewsOut,
    tags=["customers"],
    summary="Announce a product on WhatsApp to the customers who agreed (owner; requires Idempotency-Key)",
)
def send_news(
    body: NewsIn, request: Request, actor: Actor = Depends(require(Permission.CAMPAIGNS_PUBLISH))
) -> Response:
    settings = request.app.state.settings

    def link(shop_id: UUID, product_id: UUID) -> str:
        if settings.public_api_url:  # the share page carries the preview card (image, name, price)
            api = settings.public_api_url.rstrip("/")
            return f"{api}/api/v1/public/share/{shop_id}/{product_id}?ch=whatsapp"
        return f"{settings.web_app_url.rstrip('/')}/p/{shop_id}/{product_id}?ch=whatsapp"

    with IdempotencyGuard(
        request.app.state.cache, "sales.news", actor.shop_id, idempotency_key(request)
    ) as guard:
        if (replay := guard.replay()) is not None:
            return replay  # a second click or a retry never sends twice
        result = nw.SendProductNews(_uow(request), request.app.state.messenger, link)(actor, body.product_id)
        return guard.remember(
            JSONResponse(
                jsonable_encoder(NewsOut(audience=result.audience, sent=result.sent, failed=result.failed)),
                status_code=201,
                headers={"Cache-Control": NO_STORE},
            )
        )


@router.get("/customers/{customer_id}", response_model=CustomerOut, tags=["customers"])
def get_customer(
    customer_id: UUID, request: Request, actor: Actor = Depends(require(Permission.CUSTOMERS_READ))
) -> Response:
    customer = cu.GetCustomer(_uow(request))(actor, customer_id)
    return conditional_json(request, CustomerOut.of(customer), etag=strong_etag(customer.version))


@router.patch(
    "/customers/{customer_id}", response_model=CustomerOut, tags=["customers"], summary="Update (If-Match)"
)
def update_customer(
    customer_id: UUID,
    body: CustomerUpdateIn,
    request: Request,
    actor: Actor = Depends(require(Permission.CUSTOMERS_WRITE)),
) -> Response:
    customer = cu.UpdateCustomer(_uow(request))(
        actor,
        customer_id,
        expected_version=expected_version(request),
        name=body.name,
        email=body.email,
        socials=body.socials.model_dump(),
        notes=body.notes,
    )
    return conditional_json(
        request, CustomerOut.of(customer), etag=strong_etag(customer.version), cache_control=NO_STORE
    )


# --- orders ----------------------------------------------------------------------------------------------
@router.get("/orders", response_model=Page[OrderOut], tags=["orders"], summary="Orders, newest first")
def list_orders(
    request: Request,
    actor: Actor = Depends(READ),
    status: OrderStatus | None = None,
    channel: Channel | None = None,
    customer_id: UUID | None = None,
    cursor: str | None = None,
    limit: int = Query(20, ge=1, le=100),
) -> Response:
    items = od.ListOrders(_uow(request))(
        actor,
        status=status,
        channel=channel,
        customer_id=customer_id,
        after=decode_cursor(cursor),
        limit=limit,
    )
    return _page(request, actor, items, limit, OrderOut)


@router.get(
    "/orders/{order_id}", response_model=OrderDetailOut, tags=["orders"], summary="With payments and sale"
)
def get_order(order_id: UUID, request: Request, actor: Actor = Depends(READ)) -> Response:
    view = od.GetOrder(_uow(request))(actor, order_id)
    out = OrderDetailOut.of_view(view)
    etag = weak_etag(actor.shop_id, out.model_dump_json())
    return conditional_json(request, out, etag=etag)


@router.post(
    "/orders/{order_id}/confirm-payment",
    response_model=OrderOut,
    tags=["orders"],
    summary="The owner received the PayPal or bank payment: the order is paid",
)
def confirm_manual_payment(
    order_id: UUID, request: Request, actor: Actor = Depends(require(Permission.ORDERS_MANAGE))
) -> Response:
    order = od.ConfirmManualPayment(_uow(request), _clock(request))(actor, order_id)
    return conditional_json(
        request, OrderOut.of(order), etag=strong_etag(order.version), cache_control=NO_STORE
    )


@router.post("/orders/{order_id}/cancel", response_model=OrderOut, tags=["orders"])
def cancel_order(
    order_id: UUID,
    request: Request,
    body: CancelIn | None = None,
    actor: Actor = Depends(require(Permission.ORDERS_MANAGE)),
) -> Response:
    order = od.CancelOrder(_uow(request))(actor, order_id, reason=body.reason if body else None)
    return conditional_json(
        request, OrderOut.of(order), etag=strong_etag(order.version), cache_control=NO_STORE
    )


@router.put(
    "/orders/{order_id}/courier",
    response_model=OrderDetailOut,
    tags=["orders"],
    summary="Côte d'Ivoire, paid on delivery: the courier's phone and amount, before their link is given",
)
def assign_courier(
    order_id: UUID,
    body: CourierIn,
    request: Request,
    actor: Actor = Depends(require(Permission.ORDERS_MANAGE)),
) -> Response:
    od.AssignCourier(_uow(request))(actor, order_id, phone=body.phone, fee=body.fee.to_money().amount_minor)
    out = OrderDetailOut.of_view(od.GetOrder(_uow(request))(actor, order_id))
    return JSONResponse(jsonable_encoder(out), headers={"Cache-Control": NO_STORE})


@router.put(
    "/orders/{order_id}/shipment",
    response_model=OrderDetailOut,
    tags=["orders"],
    summary="Give the carrier and tracking code of a paid order: the customer is emailed (Europe)",
)
def ship_order(
    order_id: UUID,
    body: ShipmentIn,
    request: Request,
    actor: Actor = Depends(require(Permission.ORDERS_MANAGE)),
) -> Response:
    od.ShipOrder(_uow(request), _clock(request))(
        actor,
        order_id,
        carrier=body.carrier,
        tracking_code=body.tracking_code,
        tracking_url=body.tracking_url,
    )
    out = OrderDetailOut.of_view(od.GetOrder(_uow(request))(actor, order_id))
    return JSONResponse(jsonable_encoder(out), headers={"Cache-Control": NO_STORE})


@router.post(
    "/orders/{order_id}/courier/settled",
    response_model=OrderDetailOut,
    tags=["orders"],
    summary="The shop paid the courier (once the customer has paid)",
)
def settle_courier(
    order_id: UUID, request: Request, actor: Actor = Depends(require(Permission.ORDERS_MANAGE))
) -> Response:
    od.SettleCourier(_uow(request), _clock(request))(actor, order_id)
    out = OrderDetailOut.of_view(od.GetOrder(_uow(request))(actor, order_id))
    return JSONResponse(jsonable_encoder(out), headers={"Cache-Control": NO_STORE})


# --- payments and sales ----------------------------------------------------------------------------------
@router.get("/payments", response_model=Page[PaymentOut], tags=["payments"], summary="Payments, newest first")
def list_payments(
    request: Request,
    actor: Actor = Depends(READ),
    status: PaymentStatus | None = None,
    cursor: str | None = None,
    limit: int = Query(20, ge=1, le=100),
) -> Response:
    items = od.ListPayments(_uow(request))(actor, status=status, after=decode_cursor(cursor), limit=limit)
    return _page(request, actor, items, limit, PaymentOut)


@router.get(
    "/sales", response_model=Page[SaleOut], tags=["sales"], summary="Sales (paid orders), newest first"
)
def list_sales(
    request: Request,
    actor: Actor = Depends(READ),
    channel: Channel | None = None,
    customer_id: UUID | None = None,
    cursor: str | None = None,
    limit: int = Query(20, ge=1, le=100),
) -> Response:
    items = od.ListSales(_uow(request))(
        actor, channel=channel, customer_id=customer_id, after=decode_cursor(cursor), limit=limit
    )
    return _page(request, actor, items, limit, SaleOut)


@router.get(
    "/analytics",
    response_model=AnalyticsOut,
    tags=["sales"],
    summary="The shop's analysis: revenue, best and worst sellers over a period (default: the last 30 days)",
)
def analytics(
    request: Request,
    actor: Actor = Depends(READ),
    start: date | None = None,
    end: date | None = None,
) -> Response:
    today = request.app.state.clock.now().date()
    last = end or today
    first = start or last - timedelta(days=29)
    report = an.GetAnalytics(_uow(request))(
        actor,
        start=datetime.combine(first, time.min, tzinfo=UTC),
        end=datetime.combine(last + timedelta(days=1), time.min, tzinfo=UTC),
    )
    return JSONResponse(
        jsonable_encoder(AnalyticsOut.of(report)), headers={"Cache-Control": "private, max-age=60"}
    )


@router.get(
    "/analytics/monthly",
    response_model=MonthlyReportOut,
    tags=["sales"],
    summary="Month by month: revenue, VAT, charges, carts started/paid/abandoned (Business plan, owner)",
)
def analytics_monthly(
    request: Request,
    actor: Actor = Depends(require(Permission.COST_READ)),
    months: int = Query(12, ge=1, le=24),
) -> Response:
    report = an.GetMonthlyReport(_uow(request))(actor, today=_clock(request).now().date(), months=months)
    return JSONResponse(
        jsonable_encoder(MonthlyReportOut.of(report)), headers={"Cache-Control": "private, max-age=60"}
    )


@router.get(
    "/analytics/customers",
    response_model=CustomerZonesOut,
    tags=["sales"],
    summary="Customers by country and city, amount spent, best customers (Business plan)",
)
def analytics_customers(
    request: Request,
    actor: Actor = Depends(READ),
    start: date | None = None,
    end: date | None = None,
) -> Response:
    last = end or _clock(request).now().date()
    first = start or last - timedelta(days=364)
    zones = an.GetCustomerZones(_uow(request))(
        actor,
        start=datetime.combine(first, time.min, tzinfo=UTC),
        end=datetime.combine(last + timedelta(days=1), time.min, tzinfo=UTC),
    )
    return JSONResponse(
        jsonable_encoder(CustomerZonesOut.of(zones)), headers={"Cache-Control": "private, max-age=60"}
    )


COSTS = require(Permission.COST_READ)


@router.get(
    "/expenses", response_model=list[ExpenseOut], tags=["sales"], summary="The shop's charges in a period"
)
def list_expenses(
    request: Request, actor: Actor = Depends(COSTS), start: date | None = None, end: date | None = None
) -> Response:
    today = _clock(request).now().date()
    first = start or today.replace(day=1) - timedelta(days=365)
    items = ex.ListExpenses(_uow(request))(actor, start=first, end=(end or today) + timedelta(days=1))
    return JSONResponse(
        jsonable_encoder([ExpenseOut.of(e) for e in items]), headers={"Cache-Control": NO_STORE}
    )


@router.post(
    "/expenses", status_code=201, response_model=ExpenseOut, tags=["sales"], summary="Record a charge"
)
def record_expense(body: ExpenseIn, request: Request, actor: Actor = Depends(COSTS)) -> Response:
    e = ex.RecordExpense(_uow(request))(
        actor,
        spent_on=body.spent_on,
        category=body.category,
        label=body.label,
        amount_minor=body.amount_minor,
    )
    return JSONResponse(
        jsonable_encoder(ExpenseOut.of(e)), status_code=201, headers={"Cache-Control": NO_STORE}
    )


@router.delete("/expenses/{expense_id}", status_code=204, tags=["sales"], summary="Delete a charge")
def delete_expense(expense_id: UUID, request: Request, actor: Actor = Depends(COSTS)) -> Response:
    ex.DeleteExpense(_uow(request))(actor, expense_id)
    return Response(status_code=204)


@router.get("/sales/{sale_id}", response_model=SaleOut, tags=["sales"])
def get_sale(sale_id: UUID, request: Request, actor: Actor = Depends(READ)) -> Response:
    sale = od.GetSale(_uow(request))(actor, sale_id)
    return conditional_json(request, SaleOut.of(sale), etag=strong_etag(sale.version))


@router.post(
    "/sales",
    status_code=201,
    response_model=SaleOut,
    tags=["sales"],
    summary="Record a sale paid in the shop (requires Idempotency-Key): stock, receipt, customer book",
)
def record_sale(
    body: ShopSaleIn, request: Request, actor: Actor = Depends(require(Permission.SALE_CREATE))
) -> Response:
    with IdempotencyGuard(
        request.app.state.cache, "sales.record", actor.shop_id, idempotency_key(request)
    ) as guard:
        if (replay := guard.replay()) is not None:
            return replay
        sale = od.RecordShopSale(_uow(request), _clock(request))(
            actor,
            lines=[
                od.ShopSaleLine(x.variant_id, x.quantity, x.unit_price.to_money() if x.unit_price else None)
                for x in body.lines
            ],
            phone=body.phone,
            name=body.name,
            method=body.method,
            channel=body.channel,
            social_handle=body.social_handle,
            note=body.note,
        )
        return guard.remember(
            JSONResponse(
                jsonable_encoder(SaleOut.of(sale)), status_code=201, headers={"Cache-Control": NO_STORE}
            )
        )


@router.post(
    "/sales/checkout",
    status_code=201,
    response_model=ShopCheckoutOut,
    tags=["sales"],
    summary="A vendor rings up products and quantities: stock is held and the customer pays online "
    "(requires Idempotency-Key)",
    description=(
        "Returns the order and its public `token`: the payment page is `/o/{token}` (wallet, card, Apple Pay "
        "or QR code) and `GET /public/orders/{token}/qr.svg` is its QR code. Paid: a sale, the units leave "
        "the stock. Payment failed or expired: the held units are released (order `cancelled` / `expired`)."
    ),
)
def start_checkout(
    body: ShopCheckoutIn, request: Request, actor: Actor = Depends(require(Permission.SALE_CREATE))
) -> Response:
    with IdempotencyGuard(
        request.app.state.cache, "sales.checkout", actor.shop_id, idempotency_key(request)
    ) as guard:
        if (replay := guard.replay()) is not None:
            return replay
        order = od.StartShopCheckout(_uow(request), request.app.state.gateway, _clock(request))(
            actor,
            lines=[
                od.ShopSaleLine(x.variant_id, x.quantity, x.unit_price.to_money() if x.unit_price else None)
                for x in body.lines
            ],
            phone=body.phone,
            name=body.name,
            channel=body.channel,
            social_handle=body.social_handle,
            note=body.note,
            delivery=body.delivery.to_domain() if body.delivery else None,
            delivery_option=body.delivery_option,
            pay_on_delivery=body.pay_on_delivery,
            email=body.email,
            language=body.language,
            courier_phone=body.courier_phone,
            courier_fee=body.courier_fee.to_money().amount_minor if body.courier_fee else None,
        )
        return guard.remember(
            JSONResponse(
                jsonable_encoder(ShopCheckoutOut.of(order)),
                status_code=201,
                headers={"Cache-Control": NO_STORE},
            )
        )


# --- platform administrators -----------------------------------------------------------------------------
def _operator(claims: Claims = Depends(current_claims)) -> ac.Operator:
    return ac.Operator(user_id=claims.subject, is_admin=claims.is_admin)


@router.get(
    "/admin/customers",
    response_model=Page[AdminCustomerOut],
    tags=["admin"],
    summary="Platform admin: the customers of every shop (`person_id` links one person across shops)",
)
def admin_list_customers(
    request: Request,
    operator: ac.Operator = Depends(_operator),
    q: str | None = Query(None, max_length=100, description="Name, phone number or social account"),
    cursor: str | None = None,
    limit: int = Query(20, ge=1, le=100),
) -> Response:
    found = ac.AdminListCustomers(_uow(request))(operator, q=q, after=decode_cursor(cursor), limit=limit)
    items = [AdminCustomerOut.of(x.customer, x.shop_name) for x in found]
    page = Page[AdminCustomerOut](
        items=items,
        next_cursor=encode_cursor(found[-1].customer.id) if len(found) == limit else None,
    )
    return JSONResponse(jsonable_encoder(page), headers={"Cache-Control": NO_STORE})


@router.get(
    "/admin/customers/{customer_id}",
    response_model=AdminCustomerDetailOut,
    tags=["admin"],
    summary="Platform admin: one customer record and the same person's records in other shops",
)
def admin_get_customer(
    customer_id: UUID, request: Request, operator: ac.Operator = Depends(_operator)
) -> Response:
    found = ac.AdminGetCustomer(_uow(request))(operator, customer_id)
    out = AdminCustomerDetailOut(
        **AdminCustomerOut.of(found.customer, found.shop_name).model_dump(),
        other_shops=[AdminCustomerOut.of(x.customer, x.shop_name) for x in found.other_shops],
    )
    return JSONResponse(jsonable_encoder(out), headers={"Cache-Control": NO_STORE})


# --- reviews ---------------------------------------------------------------------------------------------
@router.get(
    "/reviews", response_model=list[ShopReviewOut], tags=["reviews"], summary="Customers' latest reviews"
)
def list_reviews(request: Request, actor: Actor = Depends(READ), product_id: UUID | None = None) -> Response:
    found = rv.ListReviews(_uow(request))(actor, product_id)
    return JSONResponse(
        jsonable_encoder([ShopReviewOut.of_review(r, name) for r, name in found]),
        headers={"Cache-Control": NO_STORE},
    )


@router.patch(
    "/reviews/{review_id}",
    response_model=ReviewHideOut,
    tags=["reviews"],
    summary="Hide a review from the public page, or show it again",
)
def hide_review(
    review_id: UUID,
    body: ReviewHideIn,
    request: Request,
    actor: Actor = Depends(require(Permission.ORDERS_MANAGE)),
) -> Response:
    review = rv.HideReview(_uow(request))(actor, review_id, body.hidden)
    return JSONResponse(
        jsonable_encoder(ReviewHideOut(id=review.id, hidden=review.hidden)),
        headers={"Cache-Control": NO_STORE},
    )
