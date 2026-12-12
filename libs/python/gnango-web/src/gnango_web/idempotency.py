"""Idempotency-Key handling for POSTs that create money or stock effects (offline mobile replays)."""

from __future__ import annotations

import json
from types import TracebackType
from uuid import UUID

from fastapi import Request
from fastapi.responses import JSONResponse

from gnango_web.cache import Cache
from gnango_web.errors import IdempotencyInProgress, IdempotencyKeyRequired

_IN_PROGRESS = "__in_progress__"
_TTL_SECONDS = 24 * 3600
_REPLAYED_HEADERS = ("location", "etag")


def idempotency_key(request: Request) -> str:
    key = (request.headers.get("idempotency-key") or "").strip()
    if not key or len(key) > 200:
        raise IdempotencyKeyRequired("Idempotency-Key header (1-200 chars) is required for this operation")
    return key


class IdempotencyGuard:
    """Usage in a route:

    with IdempotencyGuard(cache, "inventory.receive", actor.shop_id, key) as guard:
        if (replay := guard.replay()) is not None:
            return replay
        response = JSONResponse(...)
        return guard.remember(response)
    """

    def __init__(self, cache: Cache, scope: str, shop_id: UUID, key: str) -> None:
        self._cache = cache
        self._key = f"idem:{shop_id}:{scope}:{key}"
        self._claimed = False
        self._done = False

    def replay(self) -> JSONResponse | None:
        if self._cache.add(self._key, _IN_PROGRESS, 120):
            self._claimed = True
            return None
        stored = self._cache.get(self._key)
        if stored is None or stored == _IN_PROGRESS:
            raise IdempotencyInProgress("a request with this Idempotency-Key is still being processed")
        data = json.loads(stored)
        headers = dict(data["headers"]) | {"Idempotency-Replayed": "true"}
        return JSONResponse(data["body"], status_code=data["status"], headers=headers)

    def remember(self, response: JSONResponse) -> JSONResponse:
        body = json.loads(bytes(response.body)) if response.body else None
        headers = {k: v for k, v in response.headers.items() if k.lower() in _REPLAYED_HEADERS}
        self._cache.set(
            self._key,
            json.dumps({"status": response.status_code, "body": body, "headers": headers}),
            _TTL_SECONDS,
        )
        self._done = True
        return response

    def __enter__(self) -> IdempotencyGuard:
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        if self._claimed and not self._done:
            self._cache.delete(self._key)  # failed: let the client retry with the same key
