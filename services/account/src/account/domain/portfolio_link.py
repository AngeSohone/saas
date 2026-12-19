"""Signed, expiring links to the private portfolio.

A link carries its own expiry and a signature (HMAC-SHA256 with a server secret): nothing is stored,
nothing can be forged, and a link stops working by itself once its time is up.
Format: `v1.<expires epoch>.<nonce>.<signature>`.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum

LINK_TTL = timedelta(hours=24)
_VERSION = "v1"


class LinkState(StrEnum):
    VALID = "valid"
    EXPIRED = "expired"
    INVALID = "invalid"


@dataclass(frozen=True)
class IssuedLink:
    token: str
    expires_at: datetime


def _sign(secret: bytes, payload: str) -> str:
    digest = hmac.new(secret, payload.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def issue(secret: bytes, now: datetime, ttl: timedelta = LINK_TTL) -> IssuedLink:
    expires_at = (now + ttl).astimezone(UTC).replace(microsecond=0)
    payload = f"{_VERSION}.{int(expires_at.timestamp())}.{secrets.token_hex(8)}"
    return IssuedLink(f"{payload}.{_sign(secret, payload)}", expires_at)


def check(secret: bytes, token: str, now: datetime) -> LinkState:
    """The signature is checked first, so an unsigned or altered token never learns anything about expiry."""
    parts = (token or "").split(".")
    if len(parts) != 4 or parts[0] != _VERSION or not parts[1].isdigit():
        return LinkState.INVALID
    payload = ".".join(parts[:3])
    if not hmac.compare_digest(_sign(secret, payload), parts[3]):
        return LinkState.INVALID
    return LinkState.VALID if now.timestamp() < int(parts[1]) else LinkState.EXPIRED
