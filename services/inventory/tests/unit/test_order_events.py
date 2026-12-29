from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from gnango_kernel.clock import FixedClock
from gnango_kernel.ids import new_id
from gnango_kernel.money import Currency, Money
from gnango_kernel.permissions import Actor, Role
from inventory.application import operations as ops
from inventory.application import use_cases as uc
from inventory.application.order_events import (
    OnOrderCancelled,
    OnOrderHoldExtended,
    OnOrderPaid,
    OnOrderPlaced,
)
from inventory.domain.model import MovementReason, SupplyLineSpec
from inventory.domain.operations import ReservationStatus
from inventory.infrastructure.memory import InMemoryInventoryUow

SHOP = new_id()
OWNER = Actor.for_role(new_id(), SHOP, Role.OWNER)
NOW = datetime(2026, 12, 6, 9, tzinfo=UTC)
CLOCK = FixedClock(NOW)


@pytest.fixture
def uow():
    uow = InMemoryInventoryUow()
    uc.OnShopChanged(uow)(
        {
            "id": str(new_id()),
            "type": "account.shop.created.v1",
            "shopid": str(SHOP),
            "data": {"currency": "XOF"},
        }
    )
    return uow


def stocked(uow, quantity):
    variant = new_id()
    supply = uc.CreateSupply(uow)(
        OWNER,
        currency=Currency.XOF,
        lines=[SupplyLineSpec(variant, quantity, Money(5000, Currency.XOF), "Wax")],
    )
    uc.ReceiveSupply(uow, CLOCK)(OWNER, supply.id)
    return variant


def order_event(kind, order_id, lines, **data):
    return {
        "id": str(new_id()),
        "type": f"sales.order.{kind}.v1",
        "shopid": str(SHOP),
        "subject": str(order_id),
        "data": {
            "number": "C-000001",
            "lines": [{"variant_id": str(v), "quantity": q} for v, q in lines],
            **data,
        },
    }


def stock(uow, variant):
    [item] = uc.GetVariantStock(uow)(OWNER, variant)
    return item.on_hand, item.reserved, item.available


def test_a_placed_order_holds_its_units_until_paid(uow):
    variant, order = stocked(uow, 5), new_id()
    placed = order_event(
        "placed", order, [(variant, 2)], expires_at=(NOW + timedelta(minutes=15)).isoformat()
    )
    OnOrderPlaced(uow, CLOCK)(placed)
    OnOrderPlaced(uow, CLOCK)(placed)  # redelivered: held once
    assert stock(uow, variant) == (5, 2, 3)
    held = [e for e in uow.published if e.TYPE == "inventory.reservation.held.v1"]
    assert len(held) == 1 and held[0].reference == str(order)

    OnOrderPaid(uow, CLOCK)(order_event("paid", order, [(variant, 2)]))
    assert stock(uow, variant) == (3, 0, 3)
    [sale] = [m for m in uc.ListMovements(uow)(OWNER, variant_id=variant) if m.reason is MovementReason.SALE]
    assert (sale.quantity, sale.reference) == (-2, "order:C-000001")


def test_an_order_without_enough_stock_is_refused_whole(uow):
    a, b, order = stocked(uow, 5), stocked(uow, 1), new_id()
    OnOrderPlaced(uow, CLOCK)(order_event("placed", order, [(a, 1), (b, 2)]))
    assert stock(uow, a) == (5, 0, 5)
    [refused] = [e for e in uow.published if e.TYPE == "inventory.reservation.refused.v1"]
    assert refused.shortages == [{"variant_id": str(b), "requested": 2, "available": 1}]
    with uow:
        assert uow.reservations.by_reference(str(order)).status is ReservationStatus.REFUSED


def test_a_cancelled_order_gives_its_units_back(uow):
    variant, order = stocked(uow, 5), new_id()
    OnOrderPlaced(uow, CLOCK)(order_event("placed", order, [(variant, 4)]))
    OnOrderCancelled(uow)(order_event("cancelled", order, [(variant, 4)]))
    assert stock(uow, variant) == (5, 0, 5)


def test_a_paid_order_without_a_hold_takes_free_units_and_never_goes_below_zero(uow):
    """Paid after its hold expired, or sold in the shop: sales-service checked the units were free. If two
    sales crossed, the stock stops at zero (never below, never units held for another order)."""
    variant, late, in_shop, other = stocked(uow, 3), new_id(), new_id(), new_id()
    OnOrderPlaced(uow, CLOCK)(order_event("placed", late, [(variant, 2)]))
    ops.ExpireReservations(uow, FixedClock(NOW + timedelta(hours=1)))()
    assert stock(uow, variant) == (3, 0, 3)
    assert "inventory.reservation.expired.v1" in [e.TYPE for e in uow.published]
    OnOrderPlaced(uow, CLOCK)(order_event("placed", other, [(variant, 1)]))  # one unit held for someone else
    OnOrderPaid(uow, CLOCK)(order_event("paid", late, [(variant, 2)]))
    OnOrderPaid(uow, CLOCK)(order_event("paid", in_shop, [(variant, 1)]))
    assert stock(uow, variant) == (1, 1, 0)


def test_reservations_and_snapshots_announce_availability(uow):
    variant = stocked(uow, 3)
    OnOrderPlaced(uow, CLOCK)(order_event("placed", new_id(), [(variant, 1)]))
    assert ops.RepublishStock(uow)(SHOP) == 1
    changes = [e for e in uow.published if e.TYPE == "inventory.stock.changed.v1"]
    assert [(e.reason, e.available) for e in changes[-2:]] == [("reserved", 2), ("snapshot", 2)]
    assert UUID(str(changes[-1].variant_id)) == variant


def test_a_transfer_keeps_the_units_longer_but_never_shorter_and_at_most_a_week(uow):
    variant, order = stocked(uow, 5), new_id()
    OnOrderPlaced(uow, CLOCK)(
        order_event("placed", order, [(variant, 2)], expires_at=(NOW + timedelta(minutes=15)).isoformat())
    )

    def hold():
        return uow.reservations.by_reference(str(order))

    def extend(until):
        OnOrderHoldExtended(uow, CLOCK)(order_event("hold-extended", order, [], expires_at=until.isoformat()))

    extend(NOW + timedelta(hours=48))
    assert hold().expires_at == NOW + timedelta(hours=48)
    extend(NOW + timedelta(hours=1))  # a shorter deadline changes nothing
    assert hold().expires_at == NOW + timedelta(hours=48)
    extend(NOW + timedelta(days=30))
    assert hold().expires_at == NOW + timedelta(days=7)
    assert stock(uow, variant) == (5, 2, 3)
