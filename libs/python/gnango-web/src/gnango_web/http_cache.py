"""ETags, conditional requests and Cache-Control (docs/architecture/api.md#caching)."""

from __future__ import annotations

import hashlib
from typing import Any

from fastapi import Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from gnango_kernel.errors import VersionConflict

from gnango_web.errors import PreconditionRequired

NO_STORE = "no-store"
REVALIDATE = "private, no-cache"
SHORT_PRIVATE = "private, max-age=30, stale-while-revalidate=300"


def strong_etag(version: int) -> str:
    return f'"{version}"'


def weak_etag(*parts: object) -> str:
    digest = hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:20]
    return f'W/"{digest}"'


def _opaque(tag: str) -> str:
    tag = tag.strip()
    return tag[2:] if tag.startswith("W/") else tag


def not_modified(request: Request, etag: str) -> bool:
    header = request.headers.get("if-none-match")
    if not header:
        return False
    if header.strip() == "*":
        return True
    return _opaque(etag) in {_opaque(t) for t in header.split(",")}


def expected_version(request: Request) -> int:
    """Read the strong ETag sent in If-Match (required on updates of versioned resources)."""
    header = request.headers.get("if-match")
    if not header:
        raise PreconditionRequired("If-Match header with the resource ETag is required")
    tag = header.strip()
    if tag.startswith("W/") or not (tag.startswith('"') and tag.endswith('"')):
        raise VersionConflict('If-Match must be a strong ETag such as "3"')
    try:
        return int(tag.strip('"'))
    except ValueError as exc:
        raise VersionConflict("If-Match does not match the current version") from exc


def conditional_json(
    request: Request,
    content: Any,
    *,
    etag: str,
    cache_control: str = REVALIDATE,
    status_code: int = 200,
    headers: dict[str, str] | None = None,
) -> Response:
    common = {"ETag": etag, "Cache-Control": cache_control, "Vary": "Authorization, X-Gnango-Shop-Id"}
    if headers:
        common.update(headers)
    if status_code == 200 and not_modified(request, etag):
        return Response(status_code=304, headers=common)
    return JSONResponse(jsonable_encoder(content), status_code=status_code, headers=common)
