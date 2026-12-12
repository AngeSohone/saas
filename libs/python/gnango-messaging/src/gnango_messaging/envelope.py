"""CloudEvents 1.0 JSON envelope (ADR-0003).

Extensions: `shopid`, `aggregateversion`, `traceparent`/`tracestate` (W3C trace context,
so consumer spans join the producer's trace).
"""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from gnango_kernel.events import DomainEvent
from opentelemetry import propagate

SPEC_VERSION = "1.0"


def to_cloudevent(event: DomainEvent, source: str) -> dict[str, Any]:
    carrier: dict[str, str] = {}
    propagate.inject(carrier)  # current span -> traceparent / tracestate
    envelope: dict[str, Any] = {
        "specversion": SPEC_VERSION,
        "id": str(event.event_id),
        "source": f"gnango/{source}",
        "type": event.TYPE,
        "time": event.occurred_at.isoformat(),
        "subject": str(event.aggregate_id),
        "datacontenttype": "application/json",
        "shopid": str(event.shop_id),
        "aggregateversion": event.aggregate_version,
        "data": event.payload(),
    }
    envelope.update({k: v for k, v in carrier.items() if k in ("traceparent", "tracestate")})
    return envelope


def encode(envelope: dict[str, Any]) -> bytes:
    return json.dumps(envelope, separators=(",", ":"), ensure_ascii=False).encode()


def decode(body: bytes) -> dict[str, Any]:
    envelope = json.loads(body)
    for required in ("specversion", "id", "type", "source", "data"):
        if required not in envelope:
            raise ValueError(f"not a CloudEvent: missing '{required}'")
    return envelope


def shop_id_of(envelope: dict[str, Any]) -> UUID:
    return UUID(envelope["shopid"])
