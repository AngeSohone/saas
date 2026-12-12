"""HMAC-signed short-lived values: the OAuth `state` and the selection ticket carry their own proof."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from gnango_kernel.clock import Clock


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class FernetSealer:
    """Authenticated encryption (Fernet) with a key derived from the shared state key."""

    def __init__(self, key: str) -> None:
        self._fernet = Fernet(
            base64.urlsafe_b64encode(hashlib.sha256(b"gnango-seal|" + key.encode()).digest())
        )

    def seal(self, secret: str) -> str:
        return self._fernet.encrypt(secret.encode()).decode()

    def open(self, sealed: str, *, ttl_seconds: int) -> str | None:
        try:
            return self._fernet.decrypt(sealed.encode(), ttl=ttl_seconds).decode()
        except (InvalidToken, ValueError):
            return None


class HmacSigner:
    """`payload.signature`, signature = HMAC-SHA256(key, payload). Expiry is part of the payload."""

    def __init__(self, key: str, clock: Clock) -> None:
        self._key = key.encode()
        self._clock = clock

    def _mac(self, body: str) -> str:
        return _b64(hmac.new(self._key, body.encode(), hashlib.sha256).digest())

    def sign(self, payload: dict[str, Any], *, ttl_seconds: int) -> str:
        expires = int(self._clock.now().timestamp()) + ttl_seconds
        body = _b64(json.dumps({**payload, "exp": expires}, separators=(",", ":"), sort_keys=True).encode())
        return f"{body}.{self._mac(body)}"

    def verify(self, token: str) -> dict[str, Any] | None:
        body, _, mac = token.partition(".")
        if not body or not mac or not hmac.compare_digest(mac, self._mac(body)):
            return None
        try:
            payload = json.loads(_unb64(body))
        except (ValueError, UnicodeDecodeError):
            return None
        if not isinstance(payload, dict) or int(payload.get("exp", 0)) < int(self._clock.now().timestamp()):
            return None
        return payload
