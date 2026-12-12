"""Customer phone numbers: the customer book's key, stored in E.164 (`+2250701020304`)."""

from __future__ import annotations

import phonenumbers
from gnango_kernel.errors import DomainError


class InvalidPhone(DomainError):
    code = "INVALID_PHONE"


def normalise_phone(raw: str, country: str | None) -> str:
    """`07 01 02 03 04` in a Côte d'Ivoire shop -> `+2250701020304`; numbers starting with `+` or `00` keep
    their own country."""
    text = (raw or "").strip()
    if text.startswith("00"):
        text = "+" + text[2:]
    try:
        number = phonenumbers.parse(text, None if text.startswith("+") else (country or "CI"))
    except phonenumbers.NumberParseException as exc:
        raise InvalidPhone("enter a valid phone number", value=raw) from exc
    if not phonenumbers.is_valid_number(number):
        raise InvalidPhone("enter a valid phone number", value=raw)
    return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)


def mask_phone(e164: str) -> str:
    """For public pages (receipts): `+225 •• •• 03 04`."""
    if len(e164) < 8:
        return e164
    return f"{e164[:4]} •• •• {e164[-4:-2]} {e164[-2:]}"
