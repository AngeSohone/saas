"""Against a real PostgreSQL (Podman): migrations, row locks, versioning, RLS, outbox."""

from datetime import UTC, datetime

import pytest
from gnango_db.base import make_engine
from gnango_db.migrations import upgrade_head
from gnango_kernel.clock import FixedClock
from gnango_kernel.errors import VersionConflict
from gnango_kernel.ids import new_id
from gnango_kernel.money import Currency, Money
from gnango_kernel.permissions import Actor, Role
from gnango_messaging.tables import OutboxMessage
from gnango_testing.containers import service_database
from inventory.application import use_cases as uc
from inventory.domain.model import MovementReason, SupplyLineSpec, SupplyStatus
from inventory.infrastructure.sql import sql_uow_factory
from inventory.interfaces.cli import MIGRATIONS
from sqlmodel import Session, select

pytestmark = pytest.mark.integration
CLOCK = FixedClock(datetime(2026, 12, 4, tzinfo=UTC))


@pytest.fixture(scope="module")
def engine(pg_server_url):
    url = service_database(pg_server_url, "inventory")
    upgrade_head(MIGRATIONS, url)
    engine = make_engine(url)
    yield engine
    engine.dispose()


def new_shop(uow):
    shop = new_id()
    uc.OnShopChanged(uow)(
        {
            "id": str(new_id()),
            "type": "account.shop.created.v1",
            "shopid": str(shop),
            "data": {"currency": "XOF"},
        }
    )
    return Actor.for_role(new_id(), shop, Role.OWNER)


def test_partial_receptions_persist_lines_and_average_cost(engine):
    uow = sql_uow_factory(engine)
    owner = new_shop(uow)
    variant = new_id()
    supply = uc.CreateSupply(uow)(
        owner,
        currency=Currency.XOF,
        fees=Money(1000, Currency.XOF),
        lines=[SupplyLineSpec(variant, 10, Money(5000, Currency.XOF), "Wax")],
    )
    line_id = supply.lines[0].id
    uc.ReceiveSupply(uow, CLOCK)(owner, supply.id, quantities={line_id: 4})
    reloaded = uc.GetSupply(uow)(owner, supply.id)
    assert reloaded.status is SupplyStatus.PARTIALLY_RECEIVED and reloaded.lines[0].remaining == 6
    _, items = uc.ReceiveSupply(uow, CLOCK)(owner, supply.id)
    assert (items[0].on_hand, items[0].avg_cost) == (10, Money(5100, Currency.XOF))
    assert len(uc.ListMovements(uow)(owner, variant_id=variant)) == 2

    with Session(engine) as s:
        keys = {
            m.routing_key
            for m in s.exec(select(OutboxMessage)).all()
            if m.envelope["shopid"] == str(owner.shop_id)
        }
    assert {"inventory.supply.received.v1", "inventory.stock.changed.v1"} <= keys


def test_stale_writes_are_rejected(engine):
    uow = sql_uow_factory(engine)
    owner = new_shop(uow)
    variant = new_id()
    uc.AdjustStock(uow, CLOCK)(owner, variant_id=variant, quantity=5, reason=MovementReason.ADJUSTMENT)
    location = uc.ListLocations(uow)(owner)[0]
    with uow(owner.shop_id) as a:
        stale = a.stock.get(variant, location.id)
    uc.AdjustStock(uow, CLOCK)(owner, variant_id=variant, quantity=-1, reason=MovementReason.LOSS)
    with pytest.raises(VersionConflict), uow(owner.shop_id) as b:
        b.stock.save(stale)


def test_shops_cannot_see_each_other(engine):
    uow = sql_uow_factory(engine)
    a, b = new_shop(uow), new_shop(uow)
    uc.AdjustStock(uow, CLOCK)(a, variant_id=new_id(), quantity=1, reason=MovementReason.ADJUSTMENT)
    assert uc.ListStock(uow)(b) == []
    assert len(uc.ListStock(uow)(a)) == 1


def test_provenance_per_provider_on_postgres(engine):
    uow = sql_uow_factory(engine)
    owner = new_shop(uow)
    variant, kone, sow = new_id(), new_id(), new_id()
    for provider, qty, cost, day in ((kone, 10, 1000, 1), (sow, 5, 1200, 2), (kone, 4, 1100, 3)):
        supply = uc.CreateSupply(uow)(
            owner,
            currency=Currency.XOF,
            provider_id=provider,
            lines=[SupplyLineSpec(variant, qty, Money(cost, Currency.XOF), "Wax")],
        )
        uc.ReceiveSupply(uow, FixedClock(datetime(2026, 12, day, tzinfo=UTC)))(owner, supply.id)
    rows = uc.GetProvenance(uow)(owner, variant)
    assert [(r.provider_id, r.quantity_received, r.receptions, r.last_unit_cost) for r in rows] == [
        (kone, 14, 2, Money(1100, Currency.XOF)),
        (sow, 5, 1, Money(1200, Currency.XOF)),
    ]


def test_stock_by_category_and_filter_on_postgres(engine):
    from inventory.application.ports import UNCATEGORIZED

    uow = sql_uow_factory(engine)
    owner = new_shop(uow)
    wax, a, b = new_id(), new_id(), new_id()
    for variant, category in ((a, wax), (b, None)):
        uc.OnProductChanged(uow)(
            {
                "id": str(new_id()),
                "type": "catalog.product.created.v1",
                "shopid": str(owner.shop_id),
                "subject": str(new_id()),
                "data": {
                    "name": "P",
                    "category_id": str(category) if category else None,
                    "variants": [{"variant_id": str(variant), "min_stock": 0, "active": True}],
                },
            }
        )
    supply = uc.CreateSupply(uow)(
        owner,
        currency=Currency.XOF,
        lines=[
            SupplyLineSpec(a, 4, Money(1000, Currency.XOF), "A"),
            SupplyLineSpec(b, 6, Money(500, Currency.XOF), "B"),
        ],
    )
    uc.ReceiveSupply(uow, CLOCK)(owner, supply.id)
    uc.AdjustStock(uow, CLOCK)(owner, variant_id=b, quantity=-1, reason=MovementReason.LOSS)

    rows = {r.category_id: r for r in uc.StockByCategory(uow)(owner)}
    assert (rows[wax].on_hand, rows[wax].value) == (4, Money(4000, Currency.XOF))
    assert (rows[None].lines, rows[None].on_hand, rows[None].value) == (1, 5, Money(2500, Currency.XOF))
    assert [i.variant_id for i in uc.ListStock(uow)(owner, category=wax)] == [a]
    assert [i.variant_id for i in uc.ListStock(uow)(owner, category=UNCATEGORIZED)] == [b]


def test_stock_operations_persist_and_expiry_spans_every_shop(engine):
    from datetime import timedelta

    from inventory.application import operations as ops
    from inventory.domain.operations import CountStatus, ReservationStatus

    uow = sql_uow_factory(engine)
    owner, other = new_shop(uow), new_shop(uow)
    variant = new_id()
    supply = uc.CreateSupply(uow)(
        owner, currency=Currency.XOF, lines=[SupplyLineSpec(variant, 10, Money(5000, Currency.XOF), "Wax")]
    )
    received, _ = uc.ReceiveSupply(uow, CLOCK)(owner, supply.id)
    shop = received.location_id

    # reservations: one per shop and order reference; expiry from a system unit of work
    held = ops.ReserveStock(uow, CLOCK)(
        owner, reference="o-1", lines=[(variant, 4)], ttl=timedelta(minutes=5)
    )
    assert ops.ReserveStock(uow, CLOCK)(owner, reference="o-1", lines=[(variant, 4)]).id == held.id
    later = FixedClock(CLOCK.now() + timedelta(minutes=6))
    assert ops.ExpireReservations(uow, later)() >= 1
    assert ops.GetReservation(uow)(owner, held.id).status is ReservationStatus.EXPIRED
    assert uc.GetVariantStock(uow)(owner, variant)[0].available == 10
    with uow(other.shop_id) as foreign:  # RLS: another shop sees none of it
        assert foreign.reservations.get(held.id) is None

    # transfer, count, supplier return
    depot = uc.CreateLocation(uow)(owner, name="Dépôt").id
    ops.TransferStock(uow, CLOCK)(owner, from_location_id=shop, to_location_id=depot, lines=[(variant, 2)])
    count = ops.StartCount(uow, CLOCK)(owner, location_id=shop)
    count = ops.EnterCounts(uow)(owner, count.id, counted={variant: 7})
    done = ops.ValidateCount(uow, CLOCK)(owner, count.id, expected_version=count.version)
    assert done.status is CountStatus.VALIDATED and done.lines[0].difference == -1
    back = ops.ReturnToProvider(uow, CLOCK)(owner, supply.id, quantities={supply.lines[0].id: 2})
    assert (
        uc.GetSupply(uow)(owner, supply.id).lines[0].quantity_returned == 2 == back.lines[0].quantity_returned
    )
    value = ops.ValueStock(uow)(owner)
    assert (value.units, {v.location_id: v.on_hand for v in value.by_location}) == (7, {shop: 5, depot: 2})
    assert [t.lines[0].quantity for t in ops.ListTransfers(uow)(owner)] == [2]
