from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any, Protocol

Envelope = dict[str, Any]
Handler = Callable[[Envelope], Awaitable[None]]


class EventPublisher(Protocol):
    async def publish(self, envelope: Envelope) -> None:
        """Publish one CloudEvent; routing key = envelope['type']. Must raise if not confirmed."""
        ...


class InMemoryPublisher:
    """Test/dev publisher that records envelopes."""

    def __init__(self) -> None:
        self.published: list[Envelope] = []

    async def publish(self, envelope: Envelope) -> None:
        self.published.append(envelope)

    def types(self) -> list[str]:
        return [e["type"] for e in self.published]
