"""The PostgreSQL broker against a real PostgreSQL (needs Podman, like the other integration tests)."""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from gnango_messaging.postgres import PostgresConsumer, PostgresPublisher
from sqlalchemy import create_engine, text

pytestmark = pytest.mark.integration


def envelope(event_id: str, event_type: str = "catalog.product.created.v1") -> dict:
    return {
        "specversion": "1.0",
        "id": event_id,
        "source": "gnango/catalog",
        "type": event_type,
        "shopid": "01a2419d-e207-731d-ad9a-abe429feadc9",
        "data": {"n": event_id},
    }


async def until(predicate, timeout: float = 10.0) -> None:
    async with asyncio.timeout(timeout):
        while not predicate():
            await asyncio.sleep(0.05)


def states(url: str, consumer: str) -> dict[str, int]:
    with create_engine(url).connect() as c:
        rows = c.execute(
            text("SELECT state, count(*) FROM broker_deliveries WHERE consumer = :c GROUP BY state"),
            {"c": consumer},
        )
        return {state: n for state, n in rows}


@pytest.fixture
def url(pg_server_url: str) -> str:
    engine = create_engine(pg_server_url)
    with engine.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS broker_deliveries, broker_subscriptions, broker_events CASCADE"))
    engine.dispose()
    return pg_server_url


async def test_an_event_reaches_only_the_consumers_subscribed_to_its_type(url: str) -> None:
    got: dict[str, list[str]] = {"sales": [], "inventory": []}

    def handler(name: str):
        async def handle(e):
            got[name].append(e["id"])

        return handle

    sales = PostgresConsumer(url, "sales", {"catalog.product.created.v1": handler("sales")}, poll_s=0.1)
    inventory = PostgresConsumer(
        url, "inventory", {"inventory.stock.moved.v1": handler("inventory")}, poll_s=0.1
    )
    publisher = PostgresPublisher(url)
    await sales.start()
    await inventory.start()
    await publisher.publish(envelope("e1"))
    await publisher.publish(envelope("e1"))  # published twice (outbox retry): stored once
    await until(lambda: got["sales"])
    await asyncio.sleep(0.3)
    assert got == {"sales": ["e1"], "inventory": []}
    await sales.close(), await inventory.close(), await publisher.close()


async def test_a_failing_handler_is_retried_then_parked_as_dead(url: str) -> None:
    calls: list[str] = []

    async def boom(e) -> None:
        calls.append(e["id"])
        raise RuntimeError("no")

    consumer = PostgresConsumer(
        url, "sales", {"catalog.product.created.v1": boom}, max_attempts=3, retry_delay_s=0.1, poll_s=0.05
    )
    publisher = PostgresPublisher(url)
    await consumer.start()
    await publisher.publish(envelope("e2"))
    await until(lambda: states(url, "sales").get("dead") == 1)
    assert calls == ["e2"] * 3
    await consumer.close(), await publisher.close()


async def test_a_delivery_whose_worker_died_comes_back_after_the_lease(url: str) -> None:
    got: list[str] = []

    async def handle(e) -> None:
        got.append(e["id"])

    publisher = PostgresPublisher(url)
    first = PostgresConsumer(url, "sales", {"catalog.product.created.v1": handle}, lease_s=0.3)
    await first.start()
    await first.close()  # subscribed, then gone before any event
    await publisher.publish(envelope("e3"))
    claimed = await asyncio.to_thread(first._claim)  # a worker takes it, then dies without finishing
    assert [c[0] for c in claimed] and got == []
    second = PostgresConsumer(url, "sales", {"catalog.product.created.v1": handle}, poll_s=0.1)
    await second.start()
    await until(lambda: got == ["e3"])
    await second.close(), await publisher.close()


async def test_handled_events_are_purged_after_the_retention(url: str) -> None:
    done: list[str] = []

    async def handle(e) -> None:
        done.append(e["id"])

    consumer = PostgresConsumer(
        url, "sales", {"catalog.product.created.v1": handle}, poll_s=0.05, retention=timedelta(seconds=0)
    )
    publisher = PostgresPublisher(url)
    await consumer.start()
    await publisher.publish(envelope("e4"))
    await until(lambda: states(url, "sales").get("done") == 1)
    await asyncio.to_thread(consumer._purge)
    with create_engine(url).connect() as c:
        assert c.execute(text("SELECT count(*) FROM broker_events")).scalar() == 0
    await consumer.close(), await publisher.close()


async def test_a_notification_wakes_the_consumer_before_the_next_poll(url: str) -> None:
    got: list[str] = []

    async def handle(e) -> None:
        got.append(e["id"])

    consumer = PostgresConsumer(url, "sales", {"catalog.product.created.v1": handle}, poll_s=30)
    publisher = PostgresPublisher(url)
    await consumer.start()
    await asyncio.sleep(1)  # let the loop go to sleep and LISTEN start
    await publisher.publish(envelope("e5"))
    await until(lambda: got == ["e5"], timeout=5)  # well under the 30 s poll
    await consumer.close(), await publisher.close()
