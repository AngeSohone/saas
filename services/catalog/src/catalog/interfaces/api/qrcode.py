"""QR code images for shelf and product labels (presentation only: the domain stores the content)."""

from __future__ import annotations

import io
from enum import StrEnum

import segno

from catalog.domain.model import Variant


class QrFormat(StrEnum):
    SVG = "svg"
    PNG = "png"


MEDIA_TYPES = {QrFormat.SVG: "image/svg+xml", QrFormat.PNG: "image/png"}


def qr_content(variant: Variant) -> str:
    """What the printed code holds: the item's own QR content, else its SKU, so that a scan at the POS
    (GET /products/lookup?code=...) always finds the variant."""
    return variant.qr_code.value if variant.qr_code else variant.sku.value


def render(content: str, fmt: QrFormat, scale: int) -> bytes:
    code = segno.make(content, error="m", micro=False)
    out = io.BytesIO()
    if fmt is QrFormat.SVG:
        code.save(out, kind="svg", scale=scale, border=4, xmldecl=False, svgclass=None, lineclass=None)
    else:
        code.save(out, kind="png", scale=scale, border=4)
    return out.getvalue()
