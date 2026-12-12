from datetime import UTC, datetime

import pytest
from gnango_kernel.clock import FixedClock
from gnango_kernel.errors import DomainError, PermissionDenied, VersionConflict
from gnango_kernel.ids import new_id
from gnango_kernel.money import Currency, Money
from gnango_kernel.permissions import Actor, Role
from inventory.application import use_cases as uc
from inventory.domain.model import MovementReason, SupplyLineSpec, SupplyStatus
from inventory.infrastructure.memory import InMemoryInventoryUow

SHOP = new_id()
OWNER = Actor.for_role(new_id(), SHOP, Role.OWNER)
VENDOR = Actor.for_role(new_id(), SHOP, Role.VENDOR)
CLOCK = FixedClock(datetime(2026, 12, 4, tzinfo=UTC))


def xof(amount: int) -> Money:
    return Money(amount, Currency.XOF)


@pytest.fixture
def uow():
    return InMemoryInventoryUow()


def shop_created(uow, currency="XOF"):
    uc.OnShopChanged(uow)(
        {
            "id": str(new_id()),
            "type": "account.shop.created.v1",
            "shopid": str(SHOP),
            "data": {"currency": currency},
        }
    )


def test_shop_created_sets_up_settings_and_default_location(uow):
    shop_created(uow)
    locations = uc.ListLocations(uow)(OWNER)
    assert [(loc.name, loc.is_default) for loc in locations] == [("Boutique", True)]


def test_events_are_processed_once(uow):
    event = {"id": "e-1", "type": "account.shop.created.v1", "shopid": str(SHOP), "data": {"currency": "XOF"}}
    uc.OnShopChanged(uow)(event)
    uc.OnShopChanged(uow)(event)
    assert uow.commits == 1


def test_receive_supply_raises_stock_at_landed_cost(uow):
    shop_created(uow)
    variant = new_id()
    supply = uc.CreateSupply(uow)(
        VENDOR, currency=Currency.XOF, fees=xof(1000), lines=[SupplyLineSpec(variant, 10, xof(5000), "Wax")]
    )
    received, items = uc.ReceiveSupply(uow, CLOCK)(VENDOR, supply.id)
    assert received.status is SupplyStatus.RECEIVED
    assert (items[0].on_hand, items[0].avg_cost) == (10, xof(5100))
    assert "inventory.supply.received.v1" in uow.event_types()
    assert "inventory.stock.changed.v1" in uow.event_types()
    [movement] = uc.ListMovements(uow)(OWNER, variant_id=variant)
    assert movement.reference == f"supply:{supply.id}" and movement.reason is MovementReason.SUPPLY


def test_supply_must_be_in_shop_currency(uow):
    shop_created(uow)
    with pytest.raises(DomainError):
        uc.CreateSupply(uow)(
            OWNER, currency=Currency.EUR, lines=[SupplyLineSpec(new_id(), 1, Money(100, Currency.EUR))]
        )


def test_adjustments_need_permission_and_stock(uow):
    shop_created(uow)
    variant = new_id()
    with pytest.raises(PermissionDenied):
        uc.AdjustStock(uow, CLOCK)(VENDOR, variant_id=variant, quantity=3, reason=MovementReason.ADJUSTMENT)
    item, _ = uc.AdjustStock(uow, CLOCK)(
        OWNER, variant_id=variant, quantity=3, reason=MovementReason.ADJUSTMENT
    )
    assert item.on_hand == 3
    with pytest.raises(DomainError):
        uc.AdjustStock(uow, CLOCK)(OWNER, variant_id=variant, quantity=-5, reason=MovementReason.LOSS)
    with pytest.raises(DomainError):
        uc.AdjustStock(uow, CLOCK)(OWNER, variant_id=variant, quantity=1, reason=MovementReason.SALE)


def test_stale_version_is_rejected(uow):
    shop_created(uow)
    supply = uc.CreateSupply(uow)(OWNER, currency=Currency.XOF, lines=[SupplyLineSpec(new_id(), 1, xof(10))])
    uc.ChangeSupplyStatus(uow)(OWNER, supply.id, action="order", expected_version=1)
    with pytest.raises(VersionConflict):
        uc.UpdateSupply(uow)(OWNER, supply.id, expected_version=1, reference="BL-1")


def test_product_events_feed_labels_and_minimum_levels(uow):
    shop_created(uow)
    product, variant = new_id(), new_id()
    uc.AdjustStock(uow, CLOCK)(OWNER, variant_id=variant, quantity=3, reason=MovementReason.ADJUSTMENT)
    uc.OnProductChanged(uow)(
        {
            "id": "p-1",
            "type": "catalog.product.updated.v1",
            "shopid": str(SHOP),
            "subject": str(product),
            "data": {
                "name": "Wax",
                "active": True,
                "variants": [
                    {
                        "variant_id": str(variant),
                        "attributes": {"taille": "6y"},
                        "min_stock": 5,
                        "active": True,
                    }
                ],
            },
        }
    )
    [low] = uc.ListStock(uow)(OWNER, low_only=True)
    assert (low.label, low.min_level) == ("Wax 6y", 5)
    assert "inventory.stock.low.v1" in uow.event_types()

    uc.OnProductChanged(uow)(
        {
            "id": "p-2",
            "type": "catalog.product.archived.v1",
            "shopid": str(SHOP),
            "subject": str(product),
            "data": {"variant_ids": [str(variant)]},
        }
    )
    with pytest.raises(DomainError):
        uc.CreateSupply(uow)(OWNER, currency=Currency.XOF, lines=[SupplyLineSpec(variant, 1, xof(10))])


def _product(uow, event_id, product, variant, category):
    uc.OnProductChanged(uow)(
        {
            "id": event_id,
            "type": "catalog.product.updated.v1",
            "shopid": str(SHOP),
            "subject": str(product),
            "data": {
                "name": "P",
                "active": True,
                "category_id": str(category) if category else None,
                "variants": [{"variant_id": str(variant), "attributes": {}, "min_stock": 0, "active": True}],
            },
        }
    )


def test_stock_is_broken_down_and_filtered_by_product_category(uow):
    from inventory.application.ports import UNCATEGORIZED

    shop_created(uow)
    wax, shoes = new_id(), new_id()
    a, b, c = new_id(), new_id(), new_id()
    adjust = uc.AdjustStock(uow, CLOCK)
    adjust(OWNER, variant_id=a, quantity=7, reason=MovementReason.ADJUSTMENT)  # before its product event
    _product(uow, "e-a", new_id(), a, wax)
    _product(uow, "e-b", new_id(), b, wax)
    _product(uow, "e-c", new_id(), c, None)
    adjust(OWNER, variant_id=b, quantity=3, reason=MovementReason.ADJUSTMENT)  # after: opened with it
    adjust(OWNER, variant_id=c, quantity=12, reason=MovementReason.ADJUSTMENT)

    rows = uc.StockByCategory(uow)(OWNER)
    assert [(r.category_id, r.lines, r.on_hand) for r in rows] == [(None, 1, 12), (wax, 2, 10)]
    assert {i.variant_id for i in uc.ListStock(uow)(OWNER, category=wax)} == {a, b}
    assert [i.variant_id for i in uc.ListStock(uow)(OWNER, category=UNCATEGORIZED)] == [c]
    assert uc.ListStock(uow)(OWNER, category=shoes) == []

    _product(uow, "e-a2", new_id(), a, shoes)  # the product moves to another category
    assert {(r.category_id, r.on_hand) for r in uc.StockByCategory(uow)(OWNER)} == {
        (None, 12),
        (wax, 3),
        (shoes, 7),
    }


def test_tenants_are_isolated(uow):
    shop_created(uow)
    uc.AdjustStock(uow, CLOCK)(OWNER, variant_id=new_id(), quantity=1, reason=MovementReason.ADJUSTMENT)
    other = Actor.for_role(new_id(), new_id(), Role.OWNER)
    assert uc.ListStock(uow)(other) == []


def test_provenance_groups_receptions_by_provider(uow):
    shop_created(uow)
    variant, kone, sow = new_id(), new_id(), new_id()

    def receive(provider, qty, cost, day):
        clock = FixedClock(datetime(2026, 12, day, tzinfo=UTC))
        supply = uc.CreateSupply(uow)(
            OWNER,
            currency=Currency.XOF,
            provider_id=provider,
            lines=[SupplyLineSpec(variant, qty, xof(cost), "Wax")],
        )
        uc.ReceiveSupply(uow, clock)(OWNER, supply.id)

    receive(kone, 10, 1000, 1)
    receive(sow, 5, 1200, 2)
    receive(kone, 4, 1100, 3)
    receive(None, 1, 900, 4)  # supply recorded without a provider

    rows = uc.GetProvenance(uow)(VENDOR, variant)
    assert [(r.provider_id, r.quantity_received, r.receptions) for r in rows] == [
        (None, 1, 1),
        (kone, 14, 2),
        (sow, 5, 1),
    ]
    kone_row = rows[1]
    assert kone_row.last_unit_cost == xof(1100)
    assert (kone_row.first_received_at.day, kone_row.last_received_at.day) == (1, 3)
    [movement] = [m for m in uc.ListMovements(uow)(OWNER, variant_id=variant) if m.quantity == 5]
    assert movement.provider_id == sow


def opening(uow, event_id, variant, quantity, cost):
    uc.OnOpeningStock(uow, CLOCK)(
        {
            "id": event_id,
            "type": "catalog.product.opening-stock.v1",
            "shopid": str(SHOP),
            "subject": str(new_id()),
            "data": {
                "lines": [
                    {
                        "variant_id": str(variant),
                        "quantity": quantity,
                        "unit_cost": {"amount": cost, "currency": "XOF"} if cost else None,
                    }
                ]
            },
        }
    )


def test_an_import_declares_opening_stock_and_cost_once(uow):
    shop_created(uow)
    variant = new_id()
    opening(uow, "o-1", variant, 12, 24000)
    [item] = uc.ListStock(uow)(OWNER)
    assert (item.on_hand, item.avg_cost) == (12, xof(24000))
    [movement] = uc.ListMovements(uow)(OWNER, variant_id=variant, after=None, limit=10)
    assert movement.reason is MovementReason.OPENING

    opening(uow, "o-1", variant, 12, 24000)  # the same message again
    opening(uow, "o-2", variant, 12, 24000)  # the same file imported again
    assert uc.ListStock(uow)(OWNER)[0].on_hand == 12


def test_opening_stock_never_touches_a_variant_that_already_moved(uow):
    shop_created(uow)
    variant = new_id()
    uc.AdjustStock(uow, CLOCK)(OWNER, variant_id=variant, quantity=3, reason=MovementReason.ADJUSTMENT)
    opening(uow, "o-1", variant, 50, 100)
    assert uc.ListStock(uow)(OWNER)[0].on_hand == 3


def test_a_cost_alone_sets_the_average_cost_of_an_item_without_one(uow):
    shop_created(uow)
    variant = new_id()
    opening(uow, "o-1", variant, None, 500)
    [item] = uc.ListStock(uow)(OWNER)
    assert (item.on_hand, item.avg_cost) == (0, xof(500))
