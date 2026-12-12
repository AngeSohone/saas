"""URL major versioning and deprecation headers (docs/architecture/api.md#versioning)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import format_datetime

from fastapi import APIRouter, FastAPI, Request, Response


def api_router(version: str, **kwargs: object) -> APIRouter:
    if not version.startswith("v") or not version[1:].isdigit():
        raise ValueError("version must look like 'v1'")
    return APIRouter(prefix=f"/api/{version}", **kwargs)  # type: ignore[arg-type]


@dataclass(frozen=True)
class Deprecation:
    version: str
    deprecated_at: datetime
    sunset_at: datetime
    migration_guide: str


def install_versioning(app: FastAPI, deprecations: list[Deprecation] | None = None) -> None:
    by_prefix = {f"/api/{d.version}/": d for d in deprecations or []}

    @app.middleware("http")
    async def _version_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        path = request.url.path
        if path.startswith("/api/v"):
            version = path.split("/")[2]
            response.headers["API-Version"] = version
            for prefix, dep in by_prefix.items():
                if path.startswith(prefix):
                    response.headers["Deprecation"] = (
                        f"@{int(dep.deprecated_at.replace(tzinfo=UTC).timestamp())}"
                    )
                    response.headers["Sunset"] = format_datetime(
                        dep.sunset_at.replace(tzinfo=UTC), usegmt=True
                    )
                    response.headers["Link"] = f'<{dep.migration_guide}>; rel="deprecation"'
        return response
