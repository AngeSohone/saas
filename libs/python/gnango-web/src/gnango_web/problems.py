"""RFC 9457 problem+json for every error, with the trace id for support."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from gnango_kernel.errors import AlreadyExists, DomainError, NotFound, PermissionDenied, VersionConflict
from opentelemetry import trace
from starlette.exceptions import HTTPException as StarletteHTTPException

from gnango_web.errors import (
    IdempotencyInProgress,
    IdempotencyKeyRequired,
    PreconditionRequired,
    ShopContextRequired,
    Unauthenticated,
    UpstreamError,
)

log = logging.getLogger(__name__)
PROBLEM_JSON = "application/problem+json"

_STATUS: list[tuple[type[DomainError], int]] = [
    (Unauthenticated, 401),
    (ShopContextRequired, 403),
    (PermissionDenied, 403),
    (NotFound, 404),
    (AlreadyExists, 409),
    (IdempotencyInProgress, 409),
    (VersionConflict, 412),
    (IdempotencyKeyRequired, 428),
    (PreconditionRequired, 428),
    (UpstreamError, 502),
]


def current_trace_id() -> str | None:
    ctx = trace.get_current_span().get_span_context()
    return format(ctx.trace_id, "032x") if ctx.is_valid else None


def problem(status: int, title: str, detail: str | None, code: str, **extra: Any) -> JSONResponse:
    body: dict[str, Any] = {
        "type": f"https://docs.gnango.app/problems/{code.lower().replace('_', '-')}",
        "title": title,
        "status": status,
        "code": code,
    }
    if detail:
        body["detail"] = detail
    if (trace_id := current_trace_id()) is not None:
        body["trace_id"] = trace_id
    body.update({k: v for k, v in extra.items() if v})
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    return JSONResponse(body, status_code=status, media_type=PROBLEM_JSON, headers=headers)


def status_for(exc: DomainError) -> int:
    for cls, status in _STATUS:
        if isinstance(exc, cls):
            return status
    return 422


def install_problem_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _domain(_: Request, exc: DomainError) -> JSONResponse:
        status = status_for(exc)
        details = {k: str(v) for k, v in exc.details.items()} if exc.details else None
        return problem(status, exc.__class__.__name__, exc.message, exc.code, details=details)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {"field": ".".join(str(p) for p in e["loc"]), "message": e["msg"], "type": e["type"]}
            for e in exc.errors()
        ]
        return problem(
            422, "Validation failed", "The request is not valid.", "VALIDATION_FAILED", errors=errors
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(exc.status_code, "HTTP_ERROR")
        return problem(exc.status_code, str(exc.detail), None, code)

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error")
        return problem(
            500, "Internal error", "Something went wrong. Quote the trace id to support.", "INTERNAL"
        )
