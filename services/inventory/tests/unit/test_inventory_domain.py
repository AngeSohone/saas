from datetime import UTC, datetime

import pytest
from gnango_kernel.errors import DomainError
from gnango_kernel.ids import new_id
from gnango_kernel.money import Currency, Money
from inventory.domain.model import (
    InsufficientStock,
    InvalidSupplyState,
    MovementReason,
    StockItem,
    Supply,
    SupplyLineSpec,
    SupplyStatus,
    weighted_average,
)

NOW = datetime(2026, 12, 4, tzinfo=UTC)
SHOP = new_id()


def xof(amount: int) -> Money:
    return Money(amount, Currency.XOF)


def item(min_level: int = 0) -> StockItem:
    return StockItem.open(
        shop_id=SHOP, variant_id=new_id(), location_id=new_id(), label="Wax", min_level=min_level
    )


def test_weighted_average_cost():
    assert weighted_average(10, xof(1000), 10, xof(2000)) == xof(1500)
    assert weighted_average(0, xof(1000), 5, xof(3000)) == xof(3000)  # fresh average when stock was empty
    assert weighted_average(3, xof(1000), 1, xof(1001)) == xof(1000)  # 1000.25 rounded half-even


def test_supply_movement_updates_average_cost_and_emits_stock_changed():
    it = item()
    it.apply(10, MovementReason.SUPPLY, now=NOW, unit_cost=xof(1000))
    movement = it.apply(10, MovementReason.SUPPLY, now=NOW, unit_cost=xof(2000))
    assert (it.on_hand, it.avg_cost, movement.on_hand_after) == (20, xof(1500), 20)
    events = it.pull_events()
    assert [e.TYPE for e in events] == ["inventory.stock.changed.v1"] * 2
    assert events[-1].payload()["avg_cost"] == {"amount": 1500, "currency": "XOF"}


def test_the_stock_never_goes_below_zero():
    it = item()
    for reason in (
        MovementReason.ADJUSTMENT,
        MovementReason.SALE,
        MovementReason.COUNT,
        MovementReason.TRANSFER,
    ):
        with pytest.raises(InsufficientStock):
            it.apply(-1, reason, now=NOW)
    assert it.on_hand == 0


def test_a_sale_that_already_happened_takes_what_is_there_and_stops_at_zero():
    it = item()
    it.apply(1, MovementReason.ADJUSTMENT, now=NOW)
    movement, missing = it.take_up_to(3, MovementReason.SALE, now=NOW, reference="order:C-1")
    assert movement is not None
    assert (it.on_hand, movement.quantity, movement.on_hand_after, missing) == (0, -1, 0, 2)
    assert "2 missing" in (movement.note or "")
    assert it.take_up_to(2, MovementReason.SALE, now=NOW) == (None, 2)


def test_movement_rules():
    it = item()
    for qty, reason in (
        (0, MovementReason.ADJUSTMENT),
        (1, MovementReason.LOSS),
        (-1, MovementReason.SUPPLY),
    ):
        with pytest.raises(DomainError):
            it.apply(qty, reason, now=NOW)


def test_low_stock_is_reported_once_when_crossing_the_minimum():
    it = item(min_level=5)
    it.apply(10, MovementReason.SUPPLY, now=NOW, unit_cost=xof(100))
    it.pull_events()
    it.apply(-5, MovementReason.ADJUSTMENT, now=NOW)
    it.apply(-1, MovementReason.ADJUSTMENT, now=NOW)
    types = [e.TYPE for e in it.pull_events()]
    assert types.count("inventory.stock.low.v1") == 1


def supply(fees: int = 0, discount: int = 0) -> Supply:
    return Supply.create(
        shop_id=SHOP,
        currency=Currency.XOF,
        fees=xof(fees),
        discount=xof(discount),
        lines=[
            SupplyLineSpec(new_id(), 10, xof(1000), "Wax"),  # value 10 000
            SupplyLineSpec(new_id(), 30, xof(1000), "Bazin"),  # value 30 000
        ],
    )


def test_fees_are_spread_pro_rata_into_landed_costs():
    s = supply(fees=4000)
    receptions = s.receive(location_id=new_id(), now=NOW)
    landed = {r.line.label: r.landed_unit_cost for r in receptions}
    assert landed == {"Wax": xof(1100), "Bazin": xof(1100)}  # 1000 + 4000*(1/4)/10 ; 1000 + 4000*(3/4)/30
    assert s.status is SupplyStatus.RECEIVED
    assert s.pull_events()[-1].payload()["complete"] is True


def test_discount_lowers_landed_cost():
    s = supply(discount=8000)
    landed = {r.line.label: r.landed_unit_cost for r in s.receive(location_id=new_id(), now=NOW)}
    assert landed == {"Wax": xof(800), "Bazin": xof(800)}


def test_partial_reception_then_rest():
    s = supply()
    loc = new_id()
    wax, bazin = s.lines
    s.receive(location_id=loc, now=NOW, quantities={wax.id: 4})
    assert s.status is SupplyStatus.PARTIALLY_RECEIVED and wax.remaining == 6
    with pytest.raises(DomainError):
        s.receive(location_id=loc, now=NOW, quantities={wax.id: 7})
    with pytest.raises(DomainError):
        s.receive(location_id=new_id(), now=NOW)  # other location
    s.receive(location_id=loc, now=NOW)
    assert s.status is SupplyStatus.RECEIVED and bazin.remaining == 0
    with pytest.raises(InvalidSupplyState):
        s.receive(location_id=loc, now=NOW)


def test_supply_validation_and_lifecycle():
    with pytest.raises(DomainError):
        Supply.create(shop_id=SHOP, currency=Currency.XOF, lines=[])
    v = new_id()
    with pytest.raises(DomainError):
        Supply.create(
            shop_id=SHOP,
            currency=Currency.XOF,
            lines=[SupplyLineSpec(v, 1, xof(1)), SupplyLineSpec(v, 2, xof(1))],
        )
    with pytest.raises(DomainError):
        Supply.create(
            shop_id=SHOP, currency=Currency.XOF, lines=[SupplyLineSpec(v, 1, xof(100))], discount=xof(101)
        )
    s = supply()
    s.mark_ordered()
    s.cancel()
    with pytest.raises(InvalidSupplyState):
        s.update(reference="x")
