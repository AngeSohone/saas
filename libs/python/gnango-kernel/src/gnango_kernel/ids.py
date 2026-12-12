"""Identifiers. All ids are UUIDv7 (time-ordered), usable as keyset-pagination cursors."""

from __future__ import annotations

import os
import time
from typing import NewType
from uuid import UUID

ShopId = NewType("ShopId", UUID)
UserId = NewType("UserId", UUID)


def new_id() -> UUID:
    """Return a UUIDv7 (RFC 9562): 48-bit unix ms timestamp + version + random bits."""
    ms = time.time_ns() // 1_000_000
    rand = int.from_bytes(os.urandom(10), "big")
    value = (ms & ((1 << 48) - 1)) << 80
    value |= 0x7 << 76  # version 7
    value |= ((rand >> 68) & 0xFFF) << 64  # rand_a (12 bits)
    value |= 0b10 << 62  # RFC 4122 variant
    value |= rand & ((1 << 62) - 1)  # rand_b (62 bits)
    return UUID(int=value)
