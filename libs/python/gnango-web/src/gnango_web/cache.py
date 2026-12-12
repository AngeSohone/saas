"""Cache-aside port with Redis and in-memory adapters. Keys always include the shop id."""

from __future__ import annotations

import json
import threading
import time
from typing import Any, Protocol

from opentelemetry import metrics

_meter = metrics.get_meter("gnango.cache")
_requests = _meter.create_counter("gnango_cache_requests", description="Cache lookups by result")


class Cache(Protocol):
    def get(self, key: str) -> str | None: ...
    def set(self, key: str, value: str, ttl_seconds: int) -> None: ...
    def add(self, key: str, value: str, ttl_seconds: int) -> bool: ...
    def delete(self, *keys: str) -> None: ...
    def delete_prefix(self, prefix: str) -> None: ...


def _prefix(key: str) -> str:
    return key.split(":", 1)[0]


def get_json(cache: Cache, key: str) -> Any | None:
    raw = cache.get(key)
    _requests.add(1, {"result": "hit" if raw is not None else "miss", "prefix": _prefix(key)})
    return None if raw is None else json.loads(raw)


def set_json(cache: Cache, key: str, value: Any, ttl_seconds: int) -> None:
    cache.set(key, json.dumps(value, separators=(",", ":"), default=str), ttl_seconds)


class InMemoryCache:
    def __init__(self) -> None:
        self._data: dict[str, tuple[str, float]] = {}
        self._lock = threading.Lock()

    def _alive(self, key: str) -> str | None:
        item = self._data.get(key)
        if item is None:
            return None
        if item[1] < time.monotonic():
            del self._data[key]
            return None
        return item[0]

    def get(self, key: str) -> str | None:
        with self._lock:
            return self._alive(key)

    def set(self, key: str, value: str, ttl_seconds: int) -> None:
        with self._lock:
            self._data[key] = (value, time.monotonic() + ttl_seconds)

    def add(self, key: str, value: str, ttl_seconds: int) -> bool:
        with self._lock:
            if self._alive(key) is not None:
                return False
            self._data[key] = (value, time.monotonic() + ttl_seconds)
            return True

    def delete(self, *keys: str) -> None:
        with self._lock:
            for key in keys:
                self._data.pop(key, None)

    def delete_prefix(self, prefix: str) -> None:
        with self._lock:
            for key in [k for k in self._data if k.startswith(prefix)]:
                del self._data[key]


class RedisCache:
    def __init__(self, url: str, namespace: str) -> None:
        import redis

        self._client = redis.Redis.from_url(url, decode_responses=True)
        self._ns = namespace

    def _k(self, key: str) -> str:
        return f"{self._ns}:{key}"

    def get(self, key: str) -> str | None:
        value = self._client.get(self._k(key))
        return value if isinstance(value, str) else None

    def set(self, key: str, value: str, ttl_seconds: int) -> None:
        self._client.set(self._k(key), value, ex=ttl_seconds)

    def add(self, key: str, value: str, ttl_seconds: int) -> bool:
        return bool(self._client.set(self._k(key), value, ex=ttl_seconds, nx=True))

    def delete(self, *keys: str) -> None:
        if keys:
            self._client.delete(*(self._k(k) for k in keys))

    def delete_prefix(self, prefix: str) -> None:
        batch = list(self._client.scan_iter(match=f"{self._k(prefix)}*", count=500))
        if batch:
            self._client.delete(*batch)

    def ping(self) -> None:
        self._client.ping()
