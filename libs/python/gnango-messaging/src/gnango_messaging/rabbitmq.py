"""RabbitMQ adapter (aio-pika).

Topology per consumer service `<svc>`:

    exchange gnango.events (topic, durable)
      └─ queue <svc>.events (quorum) bound to the routing keys the service handles
    queue <svc>.events.retry (TTL) ── expired messages dead-letter back to <svc>.events
    queue <svc>.events.dlq   ── messages that failed max_attempts times (alert in Grafana)
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from typing import Any

import aio_pika
from aio_pika.abc import AbstractChannel, AbstractIncomingMessage, AbstractRobustConnection
from opentelemetry import context as otel_context
from opentelemetry import propagate, trace

from gnango_messaging.envelope import decode, encode
from gnango_messaging.ports import Envelope, Handler

log = logging.getLogger(__name__)
tracer = trace.get_tracer("gnango.messaging")

EVENTS_EXCHANGE = "gnango.events"
ATTEMPTS_HEADER = "x-gnango-attempts"


async def declare_events_exchange(channel: AbstractChannel) -> aio_pika.abc.AbstractExchange:
    return await channel.declare_exchange(EVENTS_EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True)


class RabbitMqPublisher:
    def __init__(self, url: str) -> None:
        self._url = url
        self._connection: AbstractRobustConnection | None = None
        self._exchange: aio_pika.abc.AbstractExchange | None = None
        self._lock = asyncio.Lock()

    async def _ensure(self) -> aio_pika.abc.AbstractExchange:
        async with self._lock:
            if self._exchange is None:
                self._connection = await aio_pika.connect_robust(self._url)
                channel = await self._connection.channel(publisher_confirms=True)
                self._exchange = await declare_events_exchange(channel)
            return self._exchange

    async def publish(self, envelope: Envelope) -> None:
        exchange = await self._ensure()
        headers = {k: envelope[k] for k in ("traceparent", "tracestate", "shopid") if k in envelope}
        with tracer.start_as_current_span(
            f"{envelope['type']} publish", kind=trace.SpanKind.PRODUCER
        ) as span:
            span.set_attribute("messaging.system", "rabbitmq")
            span.set_attribute("messaging.destination.name", EVENTS_EXCHANGE)
            span.set_attribute("messaging.rabbitmq.destination.routing_key", envelope["type"])
            span.set_attribute("messaging.message.id", envelope["id"])
            await exchange.publish(
                aio_pika.Message(
                    body=encode(envelope),
                    content_type="application/cloudevents+json",
                    message_id=envelope["id"],
                    type=envelope["type"],
                    delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                    headers=headers,
                ),
                routing_key=envelope["type"],
            )

    async def close(self) -> None:
        if self._connection is not None:
            await self._connection.close()
            self._connection = None
            self._exchange = None


class RabbitMqConsumer:
    """Consumes the events a service subscribed to and dispatches them to handlers by type."""

    def __init__(
        self,
        url: str,
        service: str,
        handlers: Mapping[str, Handler],
        *,
        max_attempts: int = 4,
        retry_delay_ms: int = 10_000,
        prefetch: int = 20,
    ) -> None:
        self._url = url
        self._service = service
        self._handlers = dict(handlers)
        self._max_attempts = max_attempts
        self._retry_delay_ms = retry_delay_ms
        self._prefetch = prefetch
        self.queue_name = f"{service}.events"
        self.retry_queue = f"{service}.events.retry"
        self.dlq = f"{service}.events.dlq"
        self._connection: AbstractRobustConnection | None = None
        self._channel: AbstractChannel | None = None

    async def start(self) -> None:
        self._connection = await aio_pika.connect_robust(self._url)
        self._channel = await self._connection.channel()
        await self._channel.set_qos(prefetch_count=self._prefetch)
        exchange = await declare_events_exchange(self._channel)
        queue = await self._channel.declare_queue(
            self.queue_name, durable=True, arguments={"x-queue-type": "quorum"}
        )
        for routing_key in self._handlers:
            await queue.bind(exchange, routing_key=routing_key)
        await self._channel.declare_queue(
            self.retry_queue,
            durable=True,
            arguments={
                "x-message-ttl": self._retry_delay_ms,
                "x-dead-letter-exchange": "",
                "x-dead-letter-routing-key": self.queue_name,
            },
        )
        await self._channel.declare_queue(self.dlq, durable=True, arguments={"x-queue-type": "quorum"})
        await queue.consume(self._on_message)

    async def _on_message(self, message: AbstractIncomingMessage) -> None:
        assert self._channel is not None
        headers: dict[str, Any] = dict(message.headers or {})
        carrier = {k: str(v) for k, v in headers.items() if k in ("traceparent", "tracestate")}
        token = otel_context.attach(propagate.extract(carrier))
        try:
            envelope = decode(message.body)
            handler = self._handlers.get(envelope["type"])
            with tracer.start_as_current_span(
                f"{envelope['type']} process", kind=trace.SpanKind.CONSUMER
            ) as span:
                span.set_attribute("messaging.system", "rabbitmq")
                span.set_attribute("messaging.destination.name", self.queue_name)
                span.set_attribute("messaging.message.id", envelope["id"])
                span.set_attribute("gnango.shop_id", envelope.get("shopid", ""))
                if handler is not None:
                    await handler(envelope)
            await message.ack()
        except Exception as exc:
            await self._retry_or_park(message, headers, exc)
        finally:
            otel_context.detach(token)

    async def _retry_or_park(
        self, message: AbstractIncomingMessage, headers: dict[str, Any], exc: Exception
    ) -> None:
        assert self._channel is not None
        attempts = int(headers.get(ATTEMPTS_HEADER, 0)) + 1
        headers[ATTEMPTS_HEADER] = attempts
        headers["x-gnango-last-error"] = str(exc)[:500]
        target = self.retry_queue if attempts < self._max_attempts else self.dlq
        log.warning(
            "event handling failed",
            extra={"queue": self.queue_name, "attempts": attempts, "parked": target == self.dlq},
        )
        await self._channel.default_exchange.publish(
            aio_pika.Message(
                body=message.body,
                content_type=message.content_type,
                message_id=message.message_id,
                type=message.type,
                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                headers=headers,
            ),
            routing_key=target,
        )
        await message.ack()

    async def close(self) -> None:
        if self._connection is not None:
            await self._connection.close()
