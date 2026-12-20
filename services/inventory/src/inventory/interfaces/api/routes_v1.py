"""inventory-service API v1."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import UUID

from fastapi import Depends, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from gnango_kernel.clock import Clock, SystemClock
from gnango_kernel.errors import DomainError
from gnango_kernel.permissions import Actor, Permission
from gnango_web.auth import require
from gnango_web.http_cache import (
    NO_STORE,
    REVALIDATE,
    SHORT_PRIVATE,
    conditional_json,
    expected_version,
    strong_etag,
    weak_etag,
)
from gnango_web.idempotency import IdempotencyGuard, idempotency_key
from gnango_web.pagination import Page, decode_cursor, encode_cursor
from gnango_web.schemas import MoneyModel
from gnango_web.versioning import api_router

from inventory.application import use_cases as uc
from inventory.application.ports import UNCATEGORIZED, CategoryFilter
from inventory.domain.model import SupplyStatus
from inventory.interfaces.api.schemas import (
    AdjustmentIn,
    AdjustmentOut,
    AvailabilityOut,
    LocationIn,
    LocationOut,
    MonthlySpendingOut,
    MovementOut,
    ProvenanceOut,
    ReceiveIn,
    ReceptionOut,
    StockByCategoryOut,
    StockItemOut,
    SupplyIn,
    SupplyOut,
    SupplyPatchIn,
)

router = api_router("v1")
READ = require(Permission.STOCK_READ)
SUPPLY_WRITE = require(Permission.SUPPLY_WRITE)


def _uow(request: Request):  # type: ignore[no-untyped-def]
    return request.app.state.uow_factory


def _clock(request: Request) -> Clock:
    return getattr(request.app.state, "clock", None) or SystemClock()


def _resource(
    request: Request, body: object, version: int, *, status_code: int = 200, location: str | None = None
) -> Response:
    headers = {"Location": location} if location else None
    return conditional_json(
        request,
        body,
        etag=strong_etag(version),
        cache_control=NO_STORE if status_code == 201 else REVALIDATE,
        status_code=status_code,
        headers=headers,
    )


def _page(request: Request, items: list[Any], limit: int, actor: Actor) -> Response:
    next_cursor = encode_cursor(items[-1].id) if len(items) == limit else None
    page = Page[dict](items=[i.model_dump(mode="json") for i in items], next_cursor=next_cursor)  # type: ignore[type-arg]
    etag = weak_etag(
        actor.shop_id, actor.role, *(f"{i.id}:{getattr(i, 'version', 0)}" for i in items), next_cursor
    )
    return conditional_json(request, page, etag=etag, cache_control=SHORT_PRIVATE)


def _optional_version(request: Request) -> int | None:
    return expected_version(request) if request.headers.get("if-match") else None


# --- locations -------------------------------------------------------------------------------------------
@router.get("/locations", response_model=list[LocationOut], tags=["locations"])
def list_locations(request: Request, actor: Actor = Depends(READ)) -> Response:
    locations = [LocationOut.of(loc) for loc in uc.ListLocations(_uow(request))(actor)]
    etag = weak_etag(actor.shop_id, *(f"{loc.id}:{loc.version}" for loc in locations))
    return conditional_json(request, locations, etag=etag, cache_control=SHORT_PRIVATE)


@router.post("/locations", status_code=201, response_model=LocationOut, tags=["locations"])
def create_location(
    body: LocationIn, request: Request, actor: Actor = Depends(require(Permission.LOCATIONS_MANAGE))
) -> Response:
    location = uc.CreateLocation(_uow(request))(actor, name=body.name)
    return _resource(
        request,
        LocationOut.of(location),
        location.version,
        status_code=201,
        location=f"/api/v1/locations/{location.id}",
    )


# --- stock -----------------------------------------------------------------------------------------------
@router.get("/stock", response_model=Page[StockItemOut], tags=["stock"], summary="Stock levels")
def list_stock(
    request: Request,
    actor: Actor = Depends(READ),
    location_id: UUID | None = None,
    low_only: bool = False,
    category_id: str | None = Query(
        None, description="Only this product category; `none` for products without a category"
    ),
    cursor: str | None = None,
    limit: int = Query(50, ge=1, le=200),
) -> Response:
    items = uc.ListStock(_uow(request))(
        actor,
        location_id=location_id,
        low_only=low_only,
        category=_category(category_id),
        after=decode_cursor(cursor),
        limit=limit,
    )
    return _page(request, [StockItemOut.of(i, actor) for i in items], limit, actor)


class InvalidCategoryFilter(DomainError):
    code = "INVALID_CATEGORY_FILTER"


def _category(raw: str | None) -> CategoryFilter:
    if raw is None or raw == "":
        return None
    if raw == UNCATEGORIZED:
        return UNCATEGORIZED
    try:
        return UUID(raw)
    except ValueError:
        raise InvalidCategoryFilter("category_id must be a category id or 'none'") from None


@router.get(
    "/stock/by-category",
    response_model=list[StockByCategoryOut],
    tags=["stock"],
    summary="Units on hand per product category (same location and low-stock filters as /stock)",
)
def stock_by_category(
    request: Request,
    actor: Actor = Depends(READ),
    location_id: UUID | None = None,
    low_only: bool = False,
) -> Response:
    rows = uc.StockByCategory(_uow(request))(actor, location_id=location_id, low_only=low_only)
    costs = actor.can(Permission.COST_READ)
    out = [
        StockByCategoryOut(
            category_id=r.category_id,
            lines=r.lines,
            on_hand=r.on_hand,
            value=MoneyModel.of(r.value) if costs and r.value else None,
        ).model_dump(mode="json")
        for r in rows
    ]
    etag = weak_etag(actor.shop_id, actor.role, out)
    return conditional_json(request, out, etag=etag, cache_control=SHORT_PRIVATE)


@router.get(
    "/stock/availability",
    response_model=list[AvailabilityOut],
    tags=["stock"],
    summary="Available quantity for several variants (POS, Shopify sync)",
)
def availability(
    request: Request,
    actor: Actor = Depends(READ),
    variant_id: list[UUID] = Query(min_length=1, max_length=200),
) -> Response:
    items = uc.ListStock(_uow(request))(actor, variant_ids=variant_id, limit=uc.MAX_PAGE)
    out = []
    for vid in variant_id:
        mine = [StockItemOut.of(i, actor) for i in items if i.variant_id == vid]
        out.append(
            AvailabilityOut(
                variant_id=vid,
                on_hand=sum(i.on_hand for i in mine),
                available=sum(i.available for i in mine),
                locations=mine,
            )
        )
    etag = weak_etag(actor.shop_id, actor.role, *(f"{i.id}:{i.version}" for i in items))
    return conditional_json(request, out, etag=etag, cache_control=REVALIDATE)


@router.get("/stock/movements", response_model=Page[MovementOut], tags=["stock"], summary="Movement history")
def list_movements(
    request: Request,
    actor: Actor = Depends(READ),
    variant_id: UUID | None = None,
    cursor: str | None = None,
    limit: int = Query(50, ge=1, le=200),
) -> Response:
    movements = uc.ListMovements(_uow(request))(
        actor, variant_id=variant_id, after=decode_cursor(cursor), limit=limit
    )
    return _page(request, [MovementOut.of(m, actor) for m in movements], limit, actor)


@router.get(
    "/stock/{variant_id}/provenance",
    response_model=list[ProvenanceOut],
    tags=["stock"],
    summary="Where this product variant came from: deliveries per provider",
)
def variant_provenance(variant_id: UUID, request: Request, actor: Actor = Depends(READ)) -> Response:
    rows = [ProvenanceOut.of(p, actor) for p in uc.GetProvenance(_uow(request))(actor, variant_id)]
    etag = weak_etag(
        actor.shop_id, actor.role, *(f"{r.provider_id}:{r.receptions}:{r.last_received_at}" for r in rows)
    )
    return conditional_json(request, rows, etag=etag, cache_control=REVALIDATE)


@router.get("/stock/{variant_id}", response_model=AvailabilityOut, tags=["stock"])
def variant_stock(variant_id: UUID, request: Request, actor: Actor = Depends(READ)) -> Response:
    items = [StockItemOut.of(i, actor) for i in uc.GetVariantStock(_uow(request))(actor, variant_id)]
    body = AvailabilityOut(
        variant_id=variant_id,
        on_hand=sum(i.on_hand for i in items),
        available=sum(i.available for i in items),
        locations=items,
    )
    etag = weak_etag(actor.shop_id, actor.role, *(f"{i.id}:{i.version}" for i in items))
    return conditional_json(request, body, etag=etag, cache_control=REVALIDATE)


@router.post(
    "/stock/adjustments",
    status_code=201,
    response_model=AdjustmentOut,
    tags=["stock"],
    summary="Manual adjustment or loss (requires Idempotency-Key)",
)
def adjust_stock(
    body: AdjustmentIn, request: Request, actor: Actor = Depends(require(Permission.STOCK_ADJUST))
) -> Response:
    with IdempotencyGuard(
        request.app.state.cache, "inventory.adjust", actor.shop_id, idempotency_key(request)
    ) as guard:
        if (replay := guard.replay()) is not None:
            return replay
        item, movement = uc.AdjustStock(_uow(request), _clock(request))(
            actor,
            variant_id=body.variant_id,
            quantity=body.quantity,
            reason=body.reason,
            location_id=body.location_id,
            note=body.note,
            unit_cost=body.unit_cost.to_money() if body.unit_cost else None,
        )
        out = AdjustmentOut(item=StockItemOut.of(item, actor), movement=MovementOut.of(movement, actor))
        return guard.remember(
            JSONResponse(jsonable_encoder(out), status_code=201, headers={"Cache-Control": NO_STORE})
        )


# --- supplies --------------------------------------------------------------------------------------------
@router.get(
    "/supplies/monthly",
    response_model=list[MonthlySpendingOut],
    tags=["supplies"],
    summary="What was spent on supplies each month (received supplies), for the monthly analysis",
)
def monthly_supplies(
    request: Request, actor: Actor = Depends(READ), months: int = Query(12, ge=1, le=36)
) -> list[MonthlySpendingOut]:
    now = request.app.state.clock.now()
    first = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    start = first
    for _ in range(months - 1):
        start = (start - timedelta(days=1)).replace(day=1)
    end = (first + timedelta(days=32)).replace(day=1)
    rows = uc.MonthlySupplySpending(_uow(request))(actor, start=start, end=end)
    return [
        MonthlySpendingOut(month=m, supplies=n, total=MoneyModel.of(total))  # type: ignore[arg-type]
        for m, n, total in rows
    ]


@router.get("/supplies", response_model=Page[SupplyOut], tags=["supplies"])
def list_supplies(
    request: Request,
    actor: Actor = Depends(READ),
    status: SupplyStatus | None = None,
    provider_id: UUID | None = None,
    cursor: str | None = None,
    limit: int = Query(50, ge=1, le=200),
) -> Response:
    supplies = uc.ListSupplies(_uow(request))(
        actor, status=status, provider_id=provider_id, after=decode_cursor(cursor), limit=limit
    )
    return _page(request, [SupplyOut.of(s) for s in supplies], limit, actor)


@router.post("/supplies", status_code=201, response_model=SupplyOut, tags=["supplies"])
def create_supply(body: SupplyIn, request: Request, actor: Actor = Depends(SUPPLY_WRITE)) -> Response:
    supply = uc.CreateSupply(_uow(request))(
        actor,
        currency=body.currency,
        lines=[ln.to_spec() for ln in body.lines],
        provider_id=body.provider_id,
        fees=body.fees.to_money() if body.fees else None,
        discount=body.discount.to_money() if body.discount else None,
        reference=body.reference,
        notes=body.notes,
    )
    return _resource(
        request,
        SupplyOut.of(supply),
        supply.version,
        status_code=201,
        location=f"/api/v1/supplies/{supply.id}",
    )


@router.get("/supplies/{supply_id}", response_model=SupplyOut, tags=["supplies"])
def get_supply(supply_id: UUID, request: Request, actor: Actor = Depends(READ)) -> Response:
    supply = uc.GetSupply(_uow(request))(actor, supply_id)
    return _resource(request, SupplyOut.of(supply), supply.version)


@router.patch(
    "/supplies/{supply_id}",
    response_model=SupplyOut,
    tags=["supplies"],
    summary="Edit a draft or ordered supply (requires If-Match)",
)
def patch_supply(
    supply_id: UUID, body: SupplyPatchIn, request: Request, actor: Actor = Depends(SUPPLY_WRITE)
) -> Response:
    changes = body.model_dump(exclude_unset=True, exclude={"lines", "fees", "discount"})
    for name in ("fees", "discount"):
        if (value := getattr(body, name)) is not None:
            changes[name] = value.to_money()
    supply = uc.UpdateSupply(_uow(request))(
        actor,
        supply_id,
        expected_version=expected_version(request),
        lines=[ln.to_spec() for ln in body.lines] if body.lines is not None else None,
        **changes,
    )
    return _resource(request, SupplyOut.of(supply), supply.version)


def _status_route(action: str):  # type: ignore[no-untyped-def]
    def change(supply_id: UUID, request: Request, actor: Actor = Depends(SUPPLY_WRITE)) -> Response:
        supply = uc.ChangeSupplyStatus(_uow(request))(
            actor, supply_id, action=action, expected_version=expected_version(request)
        )
        return _resource(request, SupplyOut.of(supply), supply.version)

    return change


router.add_api_route(
    "/supplies/{supply_id}/order",
    _status_route("order"),
    methods=["POST"],
    response_model=SupplyOut,
    tags=["supplies"],
    summary="Mark as ordered (requires If-Match)",
)
router.add_api_route(
    "/supplies/{supply_id}/cancel",
    _status_route("cancel"),
    methods=["POST"],
    response_model=SupplyOut,
    tags=["supplies"],
    summary="Cancel (requires If-Match)",
)


@router.post(
    "/supplies/{supply_id}/receive",
    response_model=ReceptionOut,
    tags=["supplies"],
    summary="Receive goods into stock (requires Idempotency-Key; If-Match optional)",
)
def receive_supply(
    supply_id: UUID,
    request: Request,
    body: ReceiveIn | None = None,
    actor: Actor = Depends(require(Permission.SUPPLY_RECEIVE)),
) -> Response:
    body = body or ReceiveIn()
    with IdempotencyGuard(
        request.app.state.cache, f"inventory.receive:{supply_id}", actor.shop_id, idempotency_key(request)
    ) as guard:
        if (replay := guard.replay()) is not None:
            return replay
        supply, items = uc.ReceiveSupply(_uow(request), _clock(request))(
            actor,
            supply_id,
            location_id=body.location_id,
            quantities={ln.line_id: ln.quantity for ln in body.lines} if body.lines is not None else None,
            expected_version=_optional_version(request),
        )
        out = ReceptionOut(supply=SupplyOut.of(supply), stock=[StockItemOut.of(i, actor) for i in items])
        return guard.remember(
            JSONResponse(
                jsonable_encoder(out),
                headers={"ETag": strong_etag(supply.version), "Cache-Control": NO_STORE},
            )
        )
