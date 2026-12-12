from datetime import UTC, datetime, timedelta

import pytest
from gnango_kernel.clock import FixedClock
from gnango_kernel.errors import DomainError, PermissionDenied
from gnango_kernel.ids import new_id
from gnango_kernel.money import Currency, Money
from gnango_kernel.permissions import Actor, Role
from inventory.application import operations as ops
from inventory.application import use_cases as uc
from inventory.domain.model import InsufficientStock, MovementReason, SupplyLineSpec
from inventory.domain.operations import CountStatus, InvalidReservationState, ReservationStatus
from inventory.infrastructure.memory import InMemoryInventoryUow

SHOP = new_id()
OWNER = Actor.for_role(new_id(), SHOP, Role.OWNER)
VENDOR = Actor.for_role(new_id(), SHOP, Role.VENDOR)
NOW = datetime(2026, 12, 6, 9, tzinfo=UTC)


def xof(amount: int) -> Money:
    return Money(amount, Currency.XOF)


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


def stocked(uow, quantity=10, cost=5000, label="Wax"):
    """A variant received in the main location; returns (variant, supply)."""
    variant = new_id()
    supply = uc.CreateSupply(uow)(
        OWNER, currency=Currency.XOF, lines=[SupplyLineSpec(variant, quantity, xof(cost), label)]
    )
    received, _ = uc.ReceiveSupply(uow, FixedClock(NOW))(OWNER, supply.id)
    return variant, received


def item(uow, variant, location=None):
    [found] = [
        i for i in uc.GetVariantStock(uow)(OWNER, variant) if location is None or i.location_id == location
    ]
    return found


# --- reservations ----------------------------------------------------------------------------------------
def test_reserved_units_are_held_until_the_order_is_paid(uow):
    variant, _ = stocked(uow, 5)
    reserve = ops.ReserveStock(uow, FixedClock(NOW))
    r = reserve(VENDOR, reference="order-1", lines=[(variant, 3)])
    assert reserve(VENDOR, reference="order-1", lines=[(variant, 3)]).id == r.id  # retry: same hold
    assert (item(uow, variant).on_hand, item(uow, variant).available) == (5, 2)
    with pytest.raises(InsufficientStock):  # the last 2 cannot be sold twice
        reserve(VENDOR, reference="order-2", lines=[(variant, 3)])

    paid = ops.ConfirmReservation(uow, FixedClock(NOW))(VENDOR, r.id)
    assert paid.status is ReservationStatus.CONFIRMED
    stock = item(uow, variant)
    assert (stock.on_hand, stock.reserved, stock.available) == (2, 0, 2)
    [sale] = [m for m in uc.ListMovements(uow)(OWNER, variant_id=variant) if m.reason is MovementReason.SALE]
    assert (sale.reason, sale.quantity, sale.reference) == (MovementReason.SALE, -3, "order:order-1")
    with pytest.raises(InvalidReservationState):
        ops.ReleaseReservation(uow)(VENDOR, r.id)


def test_a_reservation_is_all_or_nothing(uow):
    a, _ = stocked(uow, 5)
    b, _ = stocked(uow, 1)
    with pytest.raises(InsufficientStock):
        ops.ReserveStock(uow, FixedClock(NOW))(VENDOR, reference="o", lines=[(a, 2), (b, 2)])
    assert item(uow, a).reserved == 0  # nothing held


def test_cancelled_and_unpaid_orders_give_their_units_back(uow):
    variant, _ = stocked(uow, 5)
    cancelled = ops.ReserveStock(uow, FixedClock(NOW))(VENDOR, reference="c", lines=[(variant, 1)])
    ops.ReleaseReservation(uow)(VENDOR, cancelled.id)
    unpaid = ops.ReserveStock(uow, FixedClock(NOW))(
        VENDOR, reference="u", lines=[(variant, 2)], ttl=timedelta(minutes=30)
    )
    assert item(uow, variant).available == 3
    assert ops.ExpireReservations(uow, FixedClock(NOW + timedelta(minutes=29)))() == 0
    assert ops.ExpireReservations(uow, FixedClock(NOW + timedelta(minutes=31)))() == 1
    assert item(uow, variant).available == 5
    assert ops.GetReservation(uow)(OWNER, unpaid.id).status is ReservationStatus.EXPIRED
    with pytest.raises(InvalidReservationState):  # paid too late: reserve again
        ops.ConfirmReservation(uow, FixedClock(NOW + timedelta(hours=1)))(VENDOR, unpaid.id)


# --- transfers -------------------------------------------------------------------------------------------
def test_transfer_moves_units_and_their_cost(uow):
    variant, supply = stocked(uow, 10, cost=5000)
    shop = supply.location_id
    depot = uc.CreateLocation(uow)(OWNER, name="Dépôt").id
    done = ops.TransferStock(uow, FixedClock(NOW))(
        VENDOR, from_location_id=shop, to_location_id=depot, lines=[(variant, 4)], note="vitrine"
    )
    assert (item(uow, variant, shop).on_hand, item(uow, variant, depot).on_hand) == (6, 4)
    assert item(uow, variant, depot).avg_cost == xof(5000)
    assert [t.id for t in ops.ListTransfers(uow)(OWNER)] == [done.id]
    assert "inventory.transfer.done.v1" in uow.event_types()
    with pytest.raises(InsufficientStock):
        ops.TransferStock(uow, FixedClock(NOW))(
            VENDOR, from_location_id=shop, to_location_id=depot, lines=[(variant, 7)]
        )
    with pytest.raises(DomainError):
        ops.TransferStock(uow, FixedClock(NOW))(
            VENDOR, from_location_id=shop, to_location_id=shop, lines=[(variant, 1)]
        )


# --- counts ----------------------------------------------------------------------------------------------
def test_a_count_posts_only_the_differences_on_validation(uow):
    wax, _ = stocked(uow, 10, cost=5000, label="Wax")
    bazin, _ = stocked(uow, 4, cost=8000, label="Bazin")
    untouched, _ = stocked(uow, 7, label="Kente")
    count = ops.StartCount(uow, FixedClock(NOW))(VENDOR, name="Fin d'année")
    assert {(x.label, x.expected) for x in count.lines} == {("Wax", 10), ("Bazin", 4), ("Kente", 7)}

    counted = ops.EnterCounts(uow)(VENDOR, count.id, counted={wax: 8, bazin: 4})
    with pytest.raises(PermissionDenied):  # vendors count, owners validate
        ops.ValidateCount(uow, FixedClock(NOW))(VENDOR, count.id)
    done = ops.ValidateCount(uow, FixedClock(NOW))(OWNER, count.id, expected_version=counted.version)

    assert done.status is CountStatus.VALIDATED
    assert [(d.variant_id, d.difference) for d in done.differences()] == [(wax, -2)]
    assert (item(uow, wax).on_hand, item(uow, bazin).on_hand, item(uow, untouched).on_hand) == (8, 4, 7)
    [adjustment] = [
        m for m in uc.ListMovements(uow)(OWNER, variant_id=wax) if m.reason is MovementReason.COUNT
    ]
    assert (adjustment.reason, adjustment.quantity) == (MovementReason.COUNT, -2)
    with pytest.raises(DomainError):  # closed
        ops.EnterCounts(uow)(VENDOR, count.id, counted={wax: 1})


def test_a_product_found_on_the_shelf_joins_the_count(uow):
    shop_item, _ = stocked(uow, 3)
    found = new_id()
    uc.OnProductChanged(uow)(
        {
            "id": "p1",
            "type": "catalog.product.created.v1",
            "shopid": str(SHOP),
            "subject": str(new_id()),
            "data": {
                "name": "Pagne",
                "variants": [{"variant_id": str(found), "attributes": {}, "min_stock": 0, "active": True}],
            },
        }
    )
    count = ops.StartCount(uow, FixedClock(NOW))(VENDOR)
    ops.EnterCounts(uow)(VENDOR, count.id, counted={found: 2, shop_item: 3})
    ops.ValidateCount(uow, FixedClock(NOW))(OWNER, count.id)
    assert item(uow, found).on_hand == 2


# --- supplier returns ------------------------------------------------------------------------------------
def test_received_goods_go_back_to_the_provider(uow):
    variant, supply = stocked(uow, 10, cost=5000)
    line = supply.lines[0]
    back = ops.ReturnToProvider(uow, FixedClock(NOW))(
        OWNER, supply.id, quantities={line.id: 3}, reason="abîmés", expected_version=supply.version
    )
    assert back.lines[0].quantity_returned == 3
    assert (item(uow, variant).on_hand, item(uow, variant).avg_cost) == (7, xof(5000))
    [back_out] = [
        m for m in uc.ListMovements(uow)(OWNER, variant_id=variant) if m.reason is MovementReason.RETURN
    ]
    assert (back_out.quantity, back_out.note) == (-3, "abîmés")
    assert "inventory.supply.returned.v1" in uow.event_types()
    with pytest.raises(DomainError):
        ops.ReturnToProvider(uow, FixedClock(NOW))(OWNER, supply.id, quantities={line.id: 8})
    with pytest.raises(PermissionDenied):
        ops.ReturnToProvider(uow, FixedClock(NOW))(VENDOR, supply.id, quantities={line.id: 1})


# --- valuation -------------------------------------------------------------------------------------------
def test_valuation_per_location_with_reserved_units(uow):
    a, supply = stocked(uow, 10, cost=5000)
    stocked(uow, 2, cost=8000)
    ops.ReserveStock(uow, FixedClock(NOW))(VENDOR, reference="o", lines=[(a, 1)])
    value = ops.ValueStock(uow)(OWNER)
    assert (value.units, value.reserved, value.lines, value.value) == (12, 1, 2, xof(66000))
    assert [(x.location_id, x.on_hand) for x in value.by_location] == [(supply.location_id, 12)]
