from __future__ import annotations

import re
import secrets
import unicodedata
from dataclasses import dataclass
from enum import StrEnum

from gnango_kernel.errors import DomainError


class InvalidSku(DomainError):
    code = "INVALID_SKU"


class InvalidBarcode(DomainError):
    code = "INVALID_BARCODE"


_SKU = re.compile(r"^[A-Z0-9][A-Z0-9._/-]{0,63}$")


@dataclass(frozen=True, slots=True)
class Sku:
    """Shop-unique reference ("Référence" in the UI). Stored upper-case."""

    value: str

    def __post_init__(self) -> None:
        normalised = (self.value or "").strip().upper()
        if not _SKU.match(normalised):
            raise InvalidSku(f"invalid reference {self.value!r}: 1-64 letters, digits, . _ / -")
        object.__setattr__(self, "value", normalised)

    @classmethod
    def generate(cls, name: str) -> Sku:
        ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
        prefix = "".join(ch for ch in ascii_name.upper() if ch.isalnum())[:4] or "PRD"
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        return cls(f"{prefix}-{''.join(secrets.choice(alphabet) for _ in range(5))}")

    def __str__(self) -> str:
        return self.value


def _gtin_checksum_ok(digits: str) -> bool:
    body, check = digits[:-1], int(digits[-1])
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return (10 - total % 10) % 10 == check


@dataclass(frozen=True, slots=True)
class Barcode:
    """EAN-8, UPC-A, EAN-13 and GTIN-14 are checksum-validated; other (internal) codes are free text."""

    value: str

    def __post_init__(self) -> None:
        code = (self.value or "").strip()
        if not code or len(code) > 128:
            raise InvalidBarcode("barcode must be 1-128 characters")
        if code.isdigit() and len(code) in (8, 12, 13, 14) and not _gtin_checksum_ok(code):
            raise InvalidBarcode(f"barcode {code} has an invalid check digit")
        object.__setattr__(self, "value", code)

    def __str__(self) -> str:
        return self.value


class InvalidQrCode(DomainError):
    code = "INVALID_QR_CODE"


@dataclass(frozen=True, slots=True)
class QrCode:
    """Content of the QR code stuck on the item: a supplier code, a URL or any text up to 512 characters.
    When a variant has none, its printed label encodes the SKU, so scanning always finds it."""

    value: str

    def __post_init__(self) -> None:
        code = (self.value or "").strip()
        if not 1 <= len(code) <= 512:
            raise InvalidQrCode("QR code content must be 1-512 characters")
        if any(ord(ch) < 32 for ch in code):
            raise InvalidQrCode("QR code content cannot contain control characters")
        object.__setattr__(self, "value", code)

    def __str__(self) -> str:
        return self.value


class Unit(StrEnum):
    PIECE = "piece"
    KG = "kg"
    LITRE = "l"
    METRE = "m"
    PACK = "pack"
