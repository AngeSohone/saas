"""inventory-service API v1: reservations, inventory counts, transfers, supplier returns, valuation."""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from fastapi import Depends, Query, Request, Response
from gnango_kernel.errors import DomainError
from gnango_kernel.permissions import Actor, Permission
from gnango_web.auth import require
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

from inventory.application import operations as ops
from inventory.application.ports import UNCATEGORIZED, CategoryFilter
from inventory.domain.operations import CountStatus
from inventory.interfaces.api.routes_v1 import _clock, _uow
from inventory.interfaces.api.schemas import SupplyOut
from inventory.interfaces.api.schemas_ops import (
    CountEntriesIn,
    CountIn,
    CountOut,
    ReservationIn,
    ReservationOut,
    SupplyReturnIn,
    TransferIn,
    TransferOut,
    ValuationOut,
)

router = api_router("v1")
READ = require(Permission.STOCK_READ)
RESERVE = require(Permission.STOCK_RESERVE)
COUNT = require(Permission.STOCK_COUNT)


def _if_match(request: Request) -> int | None:
    return expected_version(request) if request.headers.get("if-match") else None


def _json(request: Request, body: object, version: int, status_code: int = 200) -> Response:
    return conditional_json(
        request, body, etag=strong_etag(version), cache_control=NO_STORE, status_code=status_code
    )


# --- reservations ----------------------------------------------------------------------------------------
@router.post(
    "/reservations",
    status_code=201,
    response_model=ReservationOut,
    tags=["reservations"],
    summary="Hold units for an order being paid: all lines or none (422 INSUFFICIENT_STOCK). Idempotent on "
    "`reference`.",
)
def reserve(body: ReservationIn, request: Request, actor: Actor = Depends(RESERVE)) -> Response:
    reservation = ops.ReserveStock(_uow(request), _clock(request))(
        actor,
        reference=body.reference,
        lines=[(x.variant_id, x.quantity) for x in body.lines],
        location_id=body.location_id,
        ttl=timedelta(minutes=body.hold_minutes),
    )
    return _json(request, ReservationOut.of(reservation), reservation.version, 201)


@router.get("/reservations/{reservation_id}", response_model=ReservationOut, tags=["reservations"])
def get_reservation(reservation_id: UUID, request: Request, actor: Actor = Depends(READ)) -> Response:
    reservation = ops.GetReservation(_uow(request))(actor, reservation_id)
    return _json(request, ReservationOut.of(reservation), reservation.version)


@router.post(
    "/reservations/{reservation_id}/confirm",
    response_model=ReservationOut,
    tags=["reservations"],
    summary="The order is paid: the held units leave the stock as a sale",
)
def confirm_reservation(reservation_id: UUID, request: Request, actor: Actor = Depends(RESERVE)) -> Response:
    reservation = ops.ConfirmReservation(_uow(request), _clock(request))(actor, reservation_id)
    return _json(request, ReservationOut.of(reservation), reservation.version)


@router.post(
    "/reservations/{reservation_id}/release",
    response_model=ReservationOut,
    tags=["reservations"],
    summary="The order is cancelled: the held units are available again",
)
def release_reservation(reservation_id: UUID, request: Request, actor: Actor = Depends(RESERVE)) -> Response:
    reservation = ops.ReleaseReservation(_uow(request))(actor, reservation_id)
    return _json(request, ReservationOut.of(reservation), reservation.version)


# --- transfers -------------------------------------------------------------------------------------------
@router.post(
    "/transfers",
    status_code=201,
    response_model=TransferOut,
    tags=["transfers"],
    summary="Move goods between two locations, at their average cost",
)
def transfer(
    body: TransferIn, request: Request, actor: Actor = Depends(require(Permission.STOCK_TRANSFER))
) -> Response:
    done = ops.TransferStock(_uow(request), _clock(request))(
        actor,
        from_location_id=body.from_location_id,
        to_location_id=body.to_location_id,
        lines=[(x.variant_id, x.quantity) for x in body.lines],
        note=body.note,
    )
    return _json(request, TransferOut.of(done, actor), done.version, 201)


@router.get(
    "/transfers", response_model=Page[TransferOut], tags=["transfers"], summary="Transfers, newest first"
)
def list_transfers(
    request: Request,
    actor: Actor = Depends(READ),
    cursor: str | None = None,
    limit: int = Query(20, ge=1, le=100),
) -> Response:
    items = ops.ListTransfers(_uow(request))(actor, after=decode_cursor(cursor), limit=limit)
    next_cursor = encode_cursor(items[-1].id) if len(items) == limit else None
    out = Page[TransferOut](items=[TransferOut.of(t, actor) for t in items], next_cursor=next_cursor)
    etag = weak_etag(actor.shop_id, actor.role, *(str(t.id) for t in items), next_cursor)
    return conditional_json(request, out, etag=etag, cache_control=REVALIDATE)


# --- counts ----------------------------------------------------------------------------------------------
def _category(raw: str | None) -> CategoryFilter:
    if raw in (None, ""):
        return None
    if raw == UNCATEGORIZED:
        return UNCATEGORIZED
    try:
        return UUID(raw)
    except ValueError as exc:
        raise DomainError("category_id is a category id or `none`", code="INVALID_CATEGORY") from exc


@router.post(
    "/stock-counts",
    status_code=201,
    response_model=CountOut,
    tags=["stock-counts"],
    summary="Start counting a location (all of it, or one category): lines start with the expected stock",
)
def start_count(body: CountIn, request: Request, actor: Actor = Depends(COUNT)) -> Response:
    count = ops.StartCount(_uow(request), _clock(request))(
        actor, location_id=body.location_id, category=_category(body.category_id), name=body.name
    )
    return _json(request, CountOut.of(count, actor), count.version, 201)


@router.get(
    "/stock-counts", response_model=Page[CountOut], tags=["stock-counts"], summary="Counts, newest first"
)
def list_counts(
    request: Request,
    actor: Actor = Depends(READ),
    status: CountStatus | None = None,
    cursor: str | None = None,
    limit: int = Query(20, ge=1, le=100),
) -> Response:
    items = ops.ListCounts(_uow(request))(actor, status=status, after=decode_cursor(cursor), limit=limit)
    next_cursor = encode_cursor(items[-1].id) if len(items) == limit else None
    out = Page[CountOut](
        items=[CountOut.of(c, actor, with_lines=False) for c in items], next_cursor=next_cursor
    )
    etag = weak_etag(actor.shop_id, actor.role, *(f"{c.id}:{c.version}" for c in items), next_cursor)
    return conditional_json(request, out, etag=etag, cache_control=REVALIDATE)


@router.get("/stock-counts/{count_id}", response_model=CountOut, tags=["stock-counts"])
def get_count(count_id: UUID, request: Request, actor: Actor = Depends(READ)) -> Response:
    count = ops.GetCount(_uow(request))(actor, count_id)
    return conditional_json(
        request,
        CountOut.of(count, actor),
        etag=strong_etag(count.version),
        cache_control=REVALIDATE,
    )


@router.put(
    "/stock-counts/{count_id}/lines",
    response_model=CountOut,
    tags=["stock-counts"],
    summary="Enter counted quantities (If-Match optional: several people may count at once)",
)
def enter_counts(
    count_id: UUID, body: CountEntriesIn, request: Request, actor: Actor = Depends(COUNT)
) -> Response:
    count = ops.EnterCounts(_uow(request))(
        actor,
        count_id,
        counted={x.variant_id: x.counted for x in body.lines},
        expected_version=_if_match(request),
    )
    return _json(request, CountOut.of(count, actor), count.version)


@router.post(
    "/stock-counts/{count_id}/validate",
    response_model=CountOut,
    tags=["stock-counts"],
    summary="Owner: post the differences to the stock (If-Match: the count version reviewed)",
)
def validate_count(
    count_id: UUID, request: Request, actor: Actor = Depends(require(Permission.STOCK_ADJUST))
) -> Response:
    count = ops.ValidateCount(_uow(request), _clock(request))(
        actor, count_id, expected_version=expected_version(request)
    )
    return _json(request, CountOut.of(count, actor), count.version)


@router.post("/stock-counts/{count_id}/cancel", response_model=CountOut, tags=["stock-counts"])
def cancel_count(count_id: UUID, request: Request, actor: Actor = Depends(COUNT)) -> Response:
    count = ops.CancelCount(_uow(request))(actor, count_id, expected_version=_if_match(request))
    return _json(request, CountOut.of(count, actor), count.version)


# --- supplier returns ------------------------------------------------------------------------------------
@router.post(
    "/supplies/{supply_id}/return",
    response_model=SupplyOut,
    tags=["supplies"],
    summary="Owner: send received goods back to the provider (If-Match: supply version)",
)
def return_supply(
    supply_id: UUID,
    body: SupplyReturnIn,
    request: Request,
    actor: Actor = Depends(require(Permission.STOCK_ADJUST)),
) -> Response:
    supply = ops.ReturnToProvider(_uow(request), _clock(request))(
        actor,
        supply_id,
        quantities={x.line_id: x.quantity for x in body.lines},
        reason=body.reason,
        expected_version=expected_version(request),
    )
    return _json(request, SupplyOut.of(supply), supply.version)


# --- valuation -------------------------------------------------------------------------------------------
@router.get(
    "/stock/valuation",
    response_model=ValuationOut,
    tags=["stock"],
    summary="Units, reserved units and cost value, per location and per category",
)
def valuation(request: Request, actor: Actor = Depends(READ)) -> Response:
    out = ValuationOut.of(ops.ValueStock(_uow(request))(actor), actor)
    return conditional_json(
        request,
        out,
        etag=weak_etag(actor.shop_id, actor.role, out.model_dump_json()),
        cache_control=REVALIDATE,
    )
