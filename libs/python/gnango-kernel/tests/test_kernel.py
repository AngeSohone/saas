import time
import uuid

import pytest
from gnango_kernel.errors import PermissionDenied
from gnango_kernel.events import AggregateRoot, DomainEvent
from gnango_kernel.ids import new_id
from gnango_kernel.markets import (
    InvalidCountry,
    Market,
    allowed_currencies,
    default_tax_rate,
    market_for_country,
)
from gnango_kernel.money import Currency, Money
from gnango_kernel.permissions import Actor, Permission, Role


def test_ids_are_uuid7_and_time_ordered():
    first = new_id()
    time.sleep(0.002)
    second = new_id()
    assert first.version == 7
    assert first.variant == uuid.RFC_4122
    assert first < second


@pytest.mark.parametrize("country", ["CI", "sn", "ML", "BF", "TG"])
def test_launch_countries_are_in_the_uemoa_market(country):
    assert market_for_country(country) is Market.UEMOA
    assert allowed_currencies(Market.UEMOA) == (Currency.XOF,)
    assert default_tax_rate(country) == 18


def test_other_countries():
    assert market_for_country("FR") is Market.EUROPE
    assert market_for_country("US") is Market.REST_OF_WORLD
    with pytest.raises(InvalidCountry):
        market_for_country("Senegal")


def test_vendor_cannot_see_costs():
    vendor = Actor.for_role(new_id(), new_id(), Role.VENDOR)
    assert vendor.can(Permission.SUPPLY_RECEIVE)
    with pytest.raises(PermissionDenied):
        vendor.require(Permission.COST_READ)


def test_aggregate_collects_events_once():
    class Thing(AggregateRoot):
        version = 1

    class ThingHappened(DomainEvent):
        TYPE = "test.thing.happened.v1"

    from dataclasses import dataclass

    @dataclass(frozen=True, kw_only=True)
    class Priced(DomainEvent):
        TYPE = "test.thing.priced.v1"
        price: Money

    thing = Thing()
    shop = new_id()
    thing.record(Priced(shop_id=shop, aggregate_id=shop, price=Money(5, Currency.XOF)))
    events = thing.pull_events()
    assert [e.TYPE for e in events] == ["test.thing.priced.v1"]
    assert events[0].payload() == {"price": {"amount": 5, "currency": "XOF"}}
    assert thing.pull_events() == []
