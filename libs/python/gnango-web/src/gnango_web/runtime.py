"""Worker process: outbox relay + RabbitMQ consumer, stopped cleanly on SIGTERM."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
from collections.abc import Awaitable, Callable, Mapping, Sequence

from gnango_messaging import Envelope, Handler, OutboxRelay
from gnango_messaging.postgres import PostgresConsumer, PostgresPublisher
from gnango_messaging.rabbitmq import RabbitMqConsumer, RabbitMqPublisher
from sqlalchemy import Engine

from gnango_web.settings import ServiceSettings
from gnango_web.telemetry import instrument_sqlalchemy, setup_telemetry

log = logging.getLogger(__name__)


def sync_handler(fn: Callable[[Envelope], None]) -> Handler:
    """Run a synchronous (DB-bound) handler in a thread."""

    async def handler(envelope: Envelope) -> None:
        await asyncio.to_thread(fn, envelope)

    return handler


#: a job run every `interval` seconds in a thread (e.g. expire unpaid reservations)
type Periodic = tuple[float, Callable[[], object]]


async def _every(interval: float, job: Callable[[], object], stop: asyncio.Event) -> None:
    name = getattr(job, "__class__", type(job)).__name__
    while not stop.is_set():
        try:
            await asyncio.to_thread(job)
        except Exception:  # a failing run is logged; the next one retries
            log.exception("periodic job failed", extra={"job": name})
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=interval)


def make_broker(
    settings: ServiceSettings, handlers: Mapping[str, Handler]
) -> tuple[RabbitMqPublisher | PostgresPublisher, RabbitMqConsumer | PostgresConsumer]:
    """The publisher and the consumer of the configured broker (BROKER=rabbitmq | postgres)."""
    if settings.broker == "postgres":
        url = settings.events_database_url or ""
        return PostgresPublisher(url), PostgresConsumer(url, settings.service_name, handlers)
    return (
        RabbitMqPublisher(settings.rabbitmq_url),
        RabbitMqConsumer(settings.rabbitmq_url, settings.service_name, handlers),
    )


async def run_worker(
    settings: ServiceSettings,
    engine: Engine,
    handlers: Mapping[str, Handler],
    periodic: Sequence[Periodic] = (),
) -> None:
    setup_telemetry(
        f"{settings.service_name}-worker",
        settings.service_version,
        settings.environment,
        settings.otel_exporter_otlp_endpoint,
        settings.log_level,
    )
    instrument_sqlalchemy(engine)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)

    publisher, consumer = make_broker(settings, handlers)
    relay = OutboxRelay(engine, publisher)
    if handlers:
        await consumer.start()
    log.info("worker started", extra={"handlers": sorted(handlers)})
    relay_task: asyncio.Task[None] = asyncio.create_task(relay.run_forever(stop=stop))
    jobs = [asyncio.create_task(_every(interval, job, stop)) for interval, job in periodic]
    await stop.wait()
    await relay_task
    await asyncio.gather(*jobs)
    await consumer.close()
    await publisher.close()
    log.info("worker stopped")


def run(coro_factory: Callable[[], Awaitable[None]]) -> None:
    asyncio.run(coro_factory())  # type: ignore[arg-type]
