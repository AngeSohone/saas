from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from gnango_kernel.clock import FixedClock
from gnango_kernel.ids import new_id
from gnango_kernel.permissions import Role
from gnango_testing import AUDIENCE, ISSUER, auth_headers
from gnango_web.cache import InMemoryCache
from inventory.application.use_cases import OnProductChanged, OnShopChanged
from inventory.infrastructure.memory import InMemoryInventoryUow
from inventory.interfaces.api.app import build_app
from inventory.settings import InventorySettings

SHOP, AWA, MOUSSA = new_id(), new_id(), new_id()
VARIANT = str(new_id())
SUPPLY = {
    "currency": "XOF",
    "reference": "BL-118",
    "fees": {"amount": 2000, "currency": "XOF"},
    "lines": [
        {
            "variant_id": VARIANT,
            "quantity": 10,
            "unit_cost": {"amount": 15000, "currency": "XOF"},
            "label": "Wax Vlisco",
        }
    ],
}


@pytest.fixture
def client(tokens):
    uow = InMemoryInventoryUow()
    OnShopChanged(uow)(
        {"id": "s1", "type": "account.shop.created.v1", "shopid": str(SHOP), "data": {"currency": "XOF"}}
    )
    app = build_app(
        InventorySettings(jwt_issuer=ISSUER, jwt_audience=AUDIENCE),
        uow_factory=uow,
        token_verifier=tokens.verifier(),
        cache=InMemoryCache(),
        clock=FixedClock(datetime(2026, 12, 4, tzinfo=UTC)),
    )
    with TestClient(app) as c:
        c.uow = uow
        yield c


@pytest.fixture
def owner(tokens):
    return auth_headers(tokens, AWA, shop_id=SHOP, role=Role.OWNER)


@pytest.fixture
def vendor(tokens):
    return auth_headers(tokens, MOUSSA, shop_id=SHOP, role=Role.VENDOR)


def test_supply_lifecycle_and_reception(client, owner, vendor):
    r = client.post("/api/v1/supplies", json=SUPPLY, headers=vendor)
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert r.json()["total"] == {"amount": 152000, "currency": "XOF"}
    assert client.post(f"/api/v1/supplies/{sid}/order", headers=vendor).status_code == 428
    assert (
        client.post(f"/api/v1/supplies/{sid}/order", headers=vendor | {"If-Match": '"1"'}).status_code == 200
    )

    assert client.post(f"/api/v1/supplies/{sid}/receive", headers=vendor).status_code == 428
    key = {"Idempotency-Key": "rcv-1"}
    received = client.post(f"/api/v1/supplies/{sid}/receive", headers=vendor | key)
    assert received.status_code == 200, received.text
    assert received.json()["supply"]["status"] == "received"
    assert received.json()["stock"][0]["on_hand"] == 10
    assert received.json()["stock"][0]["avg_cost"] is None  # vendors never see costs

    replay = client.post(f"/api/v1/supplies/{sid}/receive", headers=vendor | key)
    assert replay.headers["idempotency-replayed"] == "true" and replay.json() == received.json()

    stock = client.get(f"/api/v1/stock/{VARIANT}", headers=owner).json()
    assert stock["on_hand"] == 10
    assert stock["locations"][0]["avg_cost"] == {"amount": 15200, "currency": "XOF"}


def test_adjustment_requires_owner_and_idempotency_key(client, owner, vendor):
    body = {"variant_id": VARIANT, "quantity": 4, "note": "comptage"}
    assert (
        client.post(
            "/api/v1/stock/adjustments", json=body, headers=vendor | {"Idempotency-Key": "a"}
        ).status_code
        == 403
    )
    assert client.post("/api/v1/stock/adjustments", json=body, headers=owner).status_code == 428
    r = client.post("/api/v1/stock/adjustments", json=body, headers=owner | {"Idempotency-Key": "a"})
    assert r.status_code == 201 and r.json()["item"]["on_hand"] == 4
    loss = client.post(
        "/api/v1/stock/adjustments",
        json=body | {"quantity": -9, "reason": "loss"},
        headers=owner | {"Idempotency-Key": "b"},
    )
    assert loss.status_code == 422 and loss.json()["code"] == "INSUFFICIENT_STOCK"


def test_lists_availability_and_locations(client, owner):
    client.post(
        "/api/v1/stock/adjustments",
        json={"variant_id": VARIANT, "quantity": 2},
        headers=owner | {"Idempotency-Key": "c"},
    )
    assert client.post("/api/v1/locations", json={"name": "Dépôt"}, headers=owner).status_code == 201
    names = [loc["name"] for loc in client.get("/api/v1/locations", headers=owner).json()]
    assert names == ["Boutique", "Dépôt"]
    avail = client.get(
        f"/api/v1/stock/availability?variant_id={VARIANT}&variant_id={new_id()}", headers=owner
    )
    assert [a["available"] for a in avail.json()] == [2, 0]
    page = client.get("/api/v1/stock", headers=owner)
    assert len(page.json()["items"]) == 1
    assert (
        client.get("/api/v1/stock", headers=owner | {"If-None-Match": page.headers["etag"]}).status_code
        == 304
    )
    moves = client.get(f"/api/v1/stock/movements?variant_id={VARIANT}", headers=owner).json()["items"]
    assert moves[0]["reason"] == "adjustment"


def test_stock_by_category_endpoint_and_category_filter(client, owner, vendor):
    category = new_id()
    OnProductChanged(client.uow)(
        {
            "id": "p1",
            "type": "catalog.product.created.v1",
            "shopid": str(SHOP),
            "subject": str(new_id()),
            "data": {
                "name": "Wax",
                "category_id": str(category),
                "variants": [{"variant_id": VARIANT, "min_stock": 0, "active": True}],
            },
        }
    )
    client.post("/api/v1/supplies", json=SUPPLY, headers=owner)
    supply = client.get("/api/v1/supplies", headers=owner).json()["items"][0]
    client.post(f"/api/v1/supplies/{supply['id']}/receive", json={}, headers=owner | {"Idempotency-Key": "r"})

    rows = client.get("/api/v1/stock/by-category", headers=owner).json()
    assert rows == [
        {
            "category_id": str(category),
            "lines": 1,
            "on_hand": 10,
            "value": {"amount": 152000, "currency": "XOF"},
        }
    ]
    assert client.get("/api/v1/stock/by-category", headers=vendor).json()[0]["value"] is None
    listed = client.get(f"/api/v1/stock?category_id={category}", headers=owner).json()["items"]
    assert [i["category_id"] for i in listed] == [str(category)]
    assert client.get("/api/v1/stock?category_id=none", headers=owner).json()["items"] == []
    assert client.get("/api/v1/stock?category_id=oops", headers=owner).status_code == 422


def test_provenance_endpoint_hides_costs_from_vendors(client, owner, vendor):
    provider = str(new_id())
    sid = client.post("/api/v1/supplies", json=SUPPLY | {"provider_id": provider}, headers=owner).json()["id"]
    client.post(f"/api/v1/supplies/{sid}/receive", headers=owner | {"Idempotency-Key": "p-1"})
    [row] = client.get(f"/api/v1/stock/{VARIANT}/provenance", headers=owner).json()
    assert row["provider_id"] == provider and row["quantity_received"] == 10 and row["receptions"] == 1
    assert row["last_unit_cost"] == {"amount": 15200, "currency": "XOF"}
    assert (
        client.get(f"/api/v1/stock/{VARIANT}/provenance", headers=vendor).json()[0]["last_unit_cost"] is None
    )
    moves = client.get(f"/api/v1/stock/movements?variant_id={VARIANT}", headers=owner).json()["items"]
    assert moves[0]["provider_id"] == provider


def _received(client, owner):
    sid = client.post("/api/v1/supplies", json=SUPPLY, headers=owner).json()["id"]
    return client.post(
        f"/api/v1/supplies/{sid}/receive",
        headers=owner | {"If-Match": '"1"', "Idempotency-Key": str(new_id())},
    ).json()["supply"]


def test_reservation_count_transfer_return_and_valuation_over_http(client, owner, vendor):
    supply = _received(client, owner)
    shop = supply["location_id"]

    held = client.post(
        "/api/v1/reservations",
        json={"reference": "order-7", "lines": [{"variant_id": VARIANT, "quantity": 2}]},
        headers=vendor,
    )
    assert held.status_code == 201, held.text
    too_many = client.post(
        "/api/v1/reservations",
        json={"reference": "order-8", "lines": [{"variant_id": VARIANT, "quantity": 9}]},
        headers=vendor,
    )
    assert too_many.status_code == 422 and too_many.json()["code"] == "INSUFFICIENT_STOCK"
    assert (
        client.post(f"/api/v1/reservations/{held.json()['id']}/confirm", headers=vendor).json()["status"]
        == "confirmed"
    )

    value = client.get("/api/v1/stock/valuation", headers=owner).json()  # not taken for a variant id
    assert (value["units"], value["value"]) == (8, {"amount": 15200 * 8, "currency": "XOF"})
    assert client.get("/api/v1/stock/valuation", headers=vendor).json()["value"] is None  # costs: owners

    depot = client.post("/api/v1/locations", json={"name": "Dépôt"}, headers=owner).json()["id"]
    moved = client.post(
        "/api/v1/transfers",
        json={
            "from_location_id": shop,
            "to_location_id": depot,
            "lines": [{"variant_id": VARIANT, "quantity": 3}],
        },
        headers=vendor,
    )
    assert moved.status_code == 201 and moved.json()["units"] == 3
    assert client.get("/api/v1/transfers", headers=owner).json()["items"][0]["id"] == moved.json()["id"]

    count = client.post("/api/v1/stock-counts", json={"location_id": shop}, headers=vendor).json()
    assert count["lines"][0]["expected"] == 5
    entered = client.put(
        f"/api/v1/stock-counts/{count['id']}/lines",
        json={"lines": [{"variant_id": VARIANT, "counted": 4}]},
        headers=vendor,
    )
    assert (
        entered.json()["differences"] == 1 and entered.json()["difference_value"] is None
    )  # vendor: no cost
    assert (
        client.post(
            f"/api/v1/stock-counts/{count['id']}/validate",
            headers=vendor | {"If-Match": entered.headers["etag"]},
        ).status_code
        == 403
    )
    done = client.post(
        f"/api/v1/stock-counts/{count['id']}/validate", headers=owner | {"If-Match": entered.headers["etag"]}
    )
    assert done.json()["status"] == "validated"
    assert done.json()["difference_value"] == {"amount": -15200, "currency": "XOF"}

    line = supply["lines"][0]["id"]
    current = client.get(f"/api/v1/supplies/{supply['id']}", headers=owner)
    back = client.post(
        f"/api/v1/supplies/{supply['id']}/return",
        json={"lines": [{"line_id": line, "quantity": 1}], "reason": "abîmé"},
        headers=owner | {"If-Match": current.headers["etag"]},
    )
    assert back.status_code == 200, back.text
    assert back.json()["lines"][0]["quantity_returned"] == 1
    assert client.get(f"/api/v1/stock/{VARIANT}", headers=owner).json()["on_hand"] == 3 + 3  # shop 3, depot 3


def test_the_monthly_spending_adds_up_the_supplies_received_each_month(client, owner):
    assert client.get("/api/v1/supplies/monthly", headers=owner).json() == []
    sid = client.post("/api/v1/supplies", json=SUPPLY, headers=owner).json()["id"]
    client.post(f"/api/v1/supplies/{sid}/receive", headers=owner | {"Idempotency-Key": "m-1"})
    rows = client.get("/api/v1/supplies/monthly?months=3", headers=owner).json()
    assert rows == [{"month": "2026-12", "supplies": 1, "total": {"amount": 152000, "currency": "XOF"}}]
