"""PostgreSQL broker: the same publisher and consumer as RabbitMQ, with tables in one shared database.

Use it to run without RabbitMQ (`BROKER=postgres`, `EVENTS_DATABASE_URL=...`). Services keep their own
databases and outbox tables: only the *delivery* of events moves, to a database every service can reach
(its own `events` database and user, never a service's business database).

Tables (created on first start, idempotently):

    broker_events         one row per event (the CloudEvent as jsonb), unique by event id
    broker_subscriptions  which consumer service handles which event type (set by `PostgresConsumer.start`)
    broker_deliveries     one row per (consumer, event): pending / done / dead, attempts, next attempt

`publish` stores the event and one delivery per subscribed consumer in a single statement, then NOTIFYs.
A consumer claims due deliveries with FOR UPDATE SKIP LOCKED and a lease, so several workers share the load
and a worker that dies mid-handling gives the delivery back when the lease ends. A failed handler is retried
after `retry_delay_s`; after `max_attempts` the delivery is parked as `dead` (alert on them, like the DLQ).
As with RabbitMQ, an event published before a consumer ever subscribed is not delivered to it.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Mapping
from datetime import timedelta

import psycopg
import psycopg.sql
from opentelemetry import context as otel_context
from opentelemetry import propagate, trace
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url

from gnango_messaging.envelope import encode
from gnango_messaging.ports import Envelope, Handler

log = logging.getLogger(__name__)
tracer = trace.get_tracer("gnango.messaging")

CHANNEL = "gnango_events"
SCHEMA_LOCK = 727_274  # advisory lock: two services starting together do not race on CREATE TABLE
SCHEMA = (
    """CREATE TABLE IF NOT EXISTS broker_events (
        seq bigserial PRIMARY KEY,
        id text NOT NULL UNIQUE,
        type text NOT NULL,
        envelope jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now())""",
    """CREATE TABLE IF NOT EXISTS broker_subscriptions (
        consumer text NOT NULL,
        type text NOT NULL,
        PRIMARY KEY (consumer, type))""",
    """CREATE TABLE IF NOT EXISTS broker_deliveries (
        consumer text NOT NULL,
        seq bigint NOT NULL REFERENCES broker_events (seq) ON DELETE CASCADE,
        state text NOT NULL DEFAULT 'pending',
        attempts int NOT NULL DEFAULT 0,
        next_attempt_at timestamptz NOT NULL DEFAULT now(),
        last_error text,
        done_at timestamptz,
        PRIMARY KEY (consumer, seq))""",
    """CREATE INDEX IF NOT EXISTS ix_broker_deliveries_due
        ON broker_deliveries (consumer, next_attempt_at) WHERE state = 'pending'""",
)

PUBLISH = text(
    """WITH ev AS (
        INSERT INTO broker_events (id, type, envelope)
        VALUES (:id, :type, CAST(:envelope AS jsonb))
        ON CONFLICT (id) DO NOTHING
        RETURNING seq)
    INSERT INTO broker_deliveries (consumer, seq)
    SELECT s.consumer, ev.seq FROM ev JOIN broker_subscriptions s ON s.type = :type"""
)
CLAIM = text(
    """WITH due AS (
        SELECT seq FROM broker_deliveries
        WHERE consumer = :consumer AND state = 'pending' AND next_attempt_at <= now()
        ORDER BY seq LIMIT :batch FOR UPDATE SKIP LOCKED)
    UPDATE broker_deliveries d
    SET attempts = d.attempts + 1, next_attempt_at = now() + make_interval(secs => :lease)
    FROM due WHERE d.consumer = :consumer AND d.seq = due.seq
    RETURNING d.seq, d.attempts"""
)


def ensure_schema(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": SCHEMA_LOCK})
        for statement in SCHEMA:
            conn.execute(text(statement))


class PostgresPublisher:
    def __init__(self, url: str) -> None:
        self._engine = create_engine(url, pool_size=2, max_overflow=2, pool_pre_ping=True)
        self._ready = False

    def _publish(self, envelope: Envelope) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                PUBLISH,
                {"id": envelope["id"], "type": envelope["type"], "envelope": encode(envelope).decode()},
            )
            conn.execute(
                text("SELECT pg_notify(:channel, :type)"), {"channel": CHANNEL, "type": envelope["type"]}
            )

    async def publish(self, envelope: Envelope) -> None:
        with tracer.start_as_current_span(
            f"{envelope['type']} publish", kind=trace.SpanKind.PRODUCER
        ) as span:
            span.set_attribute("messaging.system", "postgresql")
            span.set_attribute("messaging.destination.name", "broker_events")
            span.set_attribute("messaging.message.id", envelope["id"])
            if not self._ready:
                await asyncio.to_thread(ensure_schema, self._engine)
                self._ready = True
            await asyncio.to_thread(self._publish, envelope)  # raises when not stored: the outbox retries

    async def close(self) -> None:
        self._engine.dispose()


class PostgresConsumer:
    """Handles the events a service subscribed to, by type; retries, parks and purges like RabbitMQ."""

    def __init__(
        self,
        url: str,
        service: str,
        handlers: Mapping[str, Handler],
        *,
        max_attempts: int = 4,
        retry_delay_s: float = 10.0,
        lease_s: float = 60.0,
        batch: int = 20,
        poll_s: float = 1.0,
        retention: timedelta = timedelta(days=7),
        purge_every_s: float = 3600.0,
    ) -> None:
        self._url = url
        self._engine = create_engine(url, pool_size=3, max_overflow=2, pool_pre_ping=True)
        self._service = service
        self._handlers = dict(handlers)
        self._max_attempts = max_attempts
        self._retry_delay_s = retry_delay_s
        self._lease_s = lease_s
        self._batch = batch
        self._poll_s = poll_s
        self._retention = retention
        self._purge_every_s = purge_every_s
        self._stop = asyncio.Event()
        self._wake = asyncio.Event()
        self._tasks: list[asyncio.Task[None]] = []

    # --- database (run in threads) -----------------------------------------------------------------

    def _subscribe(self) -> None:
        types = sorted(self._handlers)
        with self._engine.begin() as conn:
            conn.execute(
                text("DELETE FROM broker_subscriptions WHERE consumer = :c AND NOT (type = ANY(:types))"),
                {"c": self._service, "types": types},
            )
            for event_type in types:
                conn.execute(
                    text(
                        "INSERT INTO broker_subscriptions (consumer, type) VALUES (:c, :t) "
                        "ON CONFLICT DO NOTHING"
                    ),
                    {"c": self._service, "t": event_type},
                )

    def _claim(self) -> list[tuple[int, int, Envelope]]:
        with self._engine.begin() as conn:
            claimed = conn.execute(
                CLAIM,
                {"consumer": self._service, "batch": self._batch, "lease": self._lease_s},
            ).all()
            if not claimed:
                return []
            attempts = {row.seq: row.attempts for row in claimed}
            events = conn.execute(
                text("SELECT seq, envelope FROM broker_events WHERE seq = ANY(:seqs) ORDER BY seq"),
                {"seqs": list(attempts)},
            ).all()
        return [(row.seq, attempts[row.seq], row.envelope) for row in events]

    def _done(self, seq: int) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE broker_deliveries SET state = 'done', done_at = now(), last_error = NULL "
                    "WHERE consumer = :c AND seq = :seq"
                ),
                {"c": self._service, "seq": seq},
            )

    def _failed(self, seq: int, attempts: int, error: str) -> bool:
        """Back for another try, or parked as dead when the attempts are used up. True when parked."""
        parked = attempts >= self._max_attempts
        with self._engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE broker_deliveries SET state = :state, last_error = :error, "
                    "next_attempt_at = now() + make_interval(secs => :delay) "
                    "WHERE consumer = :c AND seq = :seq"
                ),
                {
                    "state": "dead" if parked else "pending",
                    "error": error[:500],
                    "delay": self._retry_delay_s,
                    "c": self._service,
                    "seq": seq,
                },
            )
        return parked

    def _purge(self) -> None:
        """Handled deliveries and events older than the retention go; pending and dead ones stay."""
        with self._engine.begin() as conn:
            conn.execute(
                text(
                    "DELETE FROM broker_events e WHERE e.created_at < now() - make_interval(secs => :age) "
                    "AND NOT EXISTS (SELECT 1 FROM broker_deliveries d "
                    "WHERE d.seq = e.seq AND d.state <> 'done')"
                ),
                {"age": self._retention.total_seconds()},
            )

    # --- loop --------------------------------------------------------------------------------------

    async def start(self) -> None:
        await asyncio.to_thread(ensure_schema, self._engine)
        await asyncio.to_thread(self._subscribe)
        log.info("consumer %s subscribed to %d event types", self._service, len(self._handlers))
        self._tasks = [asyncio.create_task(self._run()), asyncio.create_task(self._listen())]

    async def _run(self) -> None:
        last_purge = time.monotonic()
        while not self._stop.is_set():
            try:
                rows = await asyncio.to_thread(self._claim)
                for seq, attempts, envelope in rows:
                    await self._handle(seq, attempts, envelope)
                if time.monotonic() - last_purge > self._purge_every_s:
                    last_purge = time.monotonic()
                    await asyncio.to_thread(self._purge)
            except Exception:  # database unreachable: try again shortly
                log.exception("broker poll failed", extra={"consumer": self._service})
                rows = []
            if len(rows) < self._batch:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._wake.wait(), timeout=self._poll_s)
                self._wake.clear()

    async def _handle(self, seq: int, attempts: int, envelope: Envelope) -> None:
        carrier = {k: str(envelope[k]) for k in ("traceparent", "tracestate") if k in envelope}
        token = otel_context.attach(propagate.extract(carrier))
        try:
            handler = self._handlers.get(envelope["type"])
            with tracer.start_as_current_span(
                f"{envelope['type']} process", kind=trace.SpanKind.CONSUMER
            ) as span:
                span.set_attribute("messaging.system", "postgresql")
                span.set_attribute("messaging.destination.name", self._service)
                span.set_attribute("messaging.message.id", envelope["id"])
                span.set_attribute("gnango.shop_id", envelope.get("shopid", ""))
                if handler is not None:
                    await handler(envelope)
            await asyncio.to_thread(self._done, seq)
            log.info("consumer %s handled %s", self._service, envelope["type"])
        except Exception as exc:
            parked = await asyncio.to_thread(self._failed, seq, attempts, str(exc))
            log.warning(
                "consumer %s failed on %s (attempt %d%s): %s",
                self._service,
                envelope.get("type"),
                attempts,
                ", parked" if parked else "",
                exc,
                extra={"consumer": self._service, "attempts": attempts, "parked": parked},
            )
        finally:
            otel_context.detach(token)

    async def _listen(self) -> None:
        """Wakes the loop as soon as something is published; polling covers a missed notification."""
        dsn = make_url(self._url).set(drivername="postgresql").render_as_string(hide_password=False)
        while not self._stop.is_set():
            try:
                async with await psycopg.AsyncConnection.connect(dsn, autocommit=True) as conn:
                    await conn.execute(psycopg.sql.SQL("LISTEN {}").format(psycopg.sql.Identifier(CHANNEL)))
                    while not self._stop.is_set():
                        async for _ in conn.notifies(timeout=30):
                            self._wake.set()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.warning("broker listen failed, polling only for now", exc_info=True)
                await asyncio.sleep(5)

    async def close(self) -> None:
        self._stop.set()
        self._wake.set()
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        self._tasks = []
        self._engine.dispose()


__all__ = ["PostgresConsumer", "PostgresPublisher", "ensure_schema"]
