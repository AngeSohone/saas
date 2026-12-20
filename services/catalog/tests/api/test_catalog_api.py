import pytest
from catalog.infrastructure.media import MemoryMediaStore
from catalog.infrastructure.memory import InMemoryCatalogUow
from catalog.interfaces.api.app import build_app
from catalog.settings import CatalogSettings
from fastapi.testclient import TestClient
from gnango_kernel.ids import new_id
from gnango_kernel.permissions import Role
from gnango_testing import AUDIENCE, ISSUER, auth_headers
from gnango_web.cache import InMemoryCache

SHOP, AWA, MOUSSA = new_id(), new_id(), new_id()
PRODUCT = {
    "name": "Wax Vlisco",
    "brand": "Vlisco",
    "variants": [{"sku": "WAX-001", "prices": [{"amount": 25000, "currency": "XOF"}], "min_stock": 5}],
}


@pytest.fixture
def client(tokens):
    uow = InMemoryCatalogUow()
    app = build_app(
        CatalogSettings(jwt_issuer=ISSUER, jwt_audience=AUDIENCE),
        uow_factory=uow,
        token_verifier=tokens.verifier(),
        cache=InMemoryCache(),
        media_store=MemoryMediaStore("http://testserver/media"),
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


def test_create_get_and_conditional_get(client, owner):
    r = client.post("/api/v1/products", json=PRODUCT, headers=owner)
    assert r.status_code == 201, r.text
    assert r.headers["location"] == f"/api/v1/products/{r.json()['id']}"
    pid = r.json()["id"]
    got = client.get(f"/api/v1/products/{pid}", headers=owner)
    assert got.status_code == 200 and got.headers["etag"] == '"1"'
    assert client.get(f"/api/v1/products/{pid}", headers=owner | {"If-None-Match": '"1"'}).status_code == 304


def test_vendors_never_see_cost_prices(client, owner, vendor):
    pid = client.post("/api/v1/products", json=PRODUCT, headers=owner).json()["id"]
    variant_id = client.get(f"/api/v1/products/{pid}", headers=owner).json()["variants"][0]["id"]
    from catalog.application.use_cases import OnStockChanged

    OnStockChanged(client.uow, client.app.state.product_cache)(
        {
            "id": "e1",
            "type": "inventory.stock.changed.v1",
            "shopid": str(SHOP),
            "data": {"variant_id": variant_id, "avg_cost": {"amount": 18000, "currency": "XOF"}},
        }
    )
    assert client.get(f"/api/v1/products/{pid}", headers=owner).json()["variants"][0]["cost_price"] == {
        "amount": 18000,
        "currency": "XOF",
    }
    assert client.get(f"/api/v1/products/{pid}", headers=vendor).json()["variants"][0]["cost_price"] is None
    assert client.post("/api/v1/products", json=PRODUCT, headers=vendor).status_code == 403


def test_update_needs_if_match_and_detects_conflicts(client, owner):
    pid = client.post("/api/v1/products", json=PRODUCT, headers=owner).json()["id"]
    assert client.patch(f"/api/v1/products/{pid}", json={"name": "X"}, headers=owner).status_code == 428
    ok = client.patch(
        f"/api/v1/products/{pid}", json={"name": "Wax Hollandais"}, headers=owner | {"If-Match": '"1"'}
    )
    assert ok.status_code == 200 and ok.headers["etag"] == '"2"'
    assert (
        client.patch(
            f"/api/v1/products/{pid}", json={"name": "Y"}, headers=owner | {"If-Match": '"1"'}
        ).status_code
        == 412
    )


def test_duplicate_reference_is_a_409_problem(client, owner):
    client.post("/api/v1/products", json=PRODUCT, headers=owner)
    r = client.post("/api/v1/products", json=PRODUCT | {"name": "Other"}, headers=owner)
    assert r.status_code == 409 and r.json()["code"] == "DUPLICATE_SKU"


def test_listing_paginates_with_a_cursor_and_weak_etag(client, owner):
    for i in range(5):
        client.post(
            "/api/v1/products",
            json=PRODUCT
            | {
                "name": f"Wax {i}",
                "variants": [{"sku": f"WAX-{i}", "prices": [{"amount": 1000, "currency": "XOF"}]}],
            },
            headers=owner,
        )
    first = client.get("/api/v1/products?limit=2", headers=owner)
    body = first.json()
    assert len(body["items"]) == 2 and body["next_cursor"]
    assert first.headers["etag"].startswith('W/"') and "max-age=30" in first.headers["cache-control"]
    seen = [i["name"] for i in body["items"]]
    cursor = body["next_cursor"]
    while cursor:
        page = client.get(f"/api/v1/products?limit=2&cursor={cursor}", headers=owner).json()
        seen += [i["name"] for i in page["items"]]
        cursor = page["next_cursor"]
    assert sorted(seen) == [f"Wax {i}" for i in range(5)]
    again = client.get("/api/v1/products?limit=2", headers=owner | {"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304

    ranked = client.get("/api/v1/products?limit=2&q=wax", headers=owner).json()
    assert len(ranked["items"]) == 2 and ranked["next_cursor"] is None  # search: refine, don't page


def test_search_by_word_prefix_ignoring_accents(client, owner):
    client.post("/api/v1/products", json=PRODUCT | {"name": "Crème éclaircissante"}, headers=owner)
    client.post(
        "/api/v1/products",
        json=PRODUCT
        | {
            "name": "Savon noir",
            "variants": [{"sku": "SAV-1", "prices": [{"amount": 500, "currency": "XOF"}]}],
        },
        headers=owner,
    )

    def names(q):
        return [i["name"] for i in client.get(f"/api/v1/products?q={q}", headers=owner).json()["items"]]

    assert names("creme eclair") == ["Crème éclaircissante"]
    assert names("sav") == ["Savon noir"]
    assert names("SAV-1") == ["Savon noir"]


def test_qr_code_lookup_label_and_uniqueness(client, owner):
    qr = "https://fournisseur.example/p/88123"
    body = PRODUCT | {"variants": [PRODUCT["variants"][0] | {"qr_code": qr}]}
    created = client.post("/api/v1/products", json=body, headers=owner)
    assert created.status_code == 201, created.text
    pid, variant = created.json()["id"], created.json()["variants"][0]
    assert variant["qr_code"] == qr

    found = client.get("/api/v1/products/lookup", params={"code": qr}, headers=owner)
    assert found.status_code == 200 and found.json()["id"] == pid

    svg = client.get(f"/api/v1/products/{pid}/variants/{variant['id']}/qrcode", headers=owner)
    assert svg.status_code == 200 and svg.headers["content-type"].startswith("image/svg+xml")
    assert b"<svg" in svg.content and svg.headers["etag"]
    png = client.get(f"/api/v1/products/{pid}/variants/{variant['id']}/qrcode?format=png", headers=owner)
    assert png.status_code == 200 and png.content.startswith(b"\x89PNG")
    assert (
        client.get(
            f"/api/v1/products/{pid}/variants/{variant['id']}/qrcode",
            headers=owner | {"If-None-Match": svg.headers["etag"]},
        ).status_code
        == 304
    )

    clash = PRODUCT | {
        "name": "Autre",
        "variants": [{"sku": "AUT-1", "qr_code": qr, "prices": [{"amount": 1, "currency": "XOF"}]}],
    }
    r = client.post("/api/v1/products", json=clash, headers=owner)
    assert r.status_code == 409 and r.json()["code"] == "DUPLICATE_QR_CODE"


def test_lookup_and_providers_and_categories(client, owner, vendor):
    client.post("/api/v1/products", json=PRODUCT, headers=owner)
    assert client.get("/api/v1/products/lookup?code=wax-001", headers=vendor).json()["name"] == "Wax Vlisco"
    assert client.get("/api/v1/products/lookup?code=nope", headers=vendor).status_code == 404

    cat = client.post("/api/v1/categories", json={"name": "Tissus"}, headers=owner)
    assert cat.status_code == 201
    sub = client.post(
        "/api/v1/categories", json={"name": "Wax", "parent_id": cat.json()["id"]}, headers=owner
    )
    assert sub.status_code == 201
    assert [c["name"] for c in client.get("/api/v1/categories", headers=vendor).json()] == ["Tissus", "Wax"]

    prov = client.post("/api/v1/providers", json={"name": "Ets Diallo", "lead_time_days": 5}, headers=owner)
    assert prov.status_code == 201
    patched = client.patch(
        f"/api/v1/providers/{prov.json()['id']}",
        json={"phone": "+221771234567"},
        headers=owner | {"If-Match": '"1"'},
    )
    assert patched.json()["phone"] == "+221771234567"
    assert client.get("/api/v1/providers", headers=vendor).json()["items"][0]["name"] == "Ets Diallo"


def test_product_main_provider(client, owner, vendor):
    kone = client.post("/api/v1/providers", json={"name": "Établissements Koné"}, headers=owner).json()
    sow = client.post("/api/v1/providers", json={"name": "Dakar Cosmétiques"}, headers=owner).json()
    r = client.post("/api/v1/products", json=PRODUCT | {"provider_id": kone["id"]}, headers=owner)
    assert r.status_code == 201 and r.json()["provider_id"] == kone["id"]
    pid = r.json()["id"]

    by_provider = client.get(f"/api/v1/products?provider_id={kone['id']}", headers=vendor).json()["items"]
    assert [p["id"] for p in by_provider] == [pid]
    assert client.get(f"/api/v1/products?provider_id={sow['id']}", headers=owner).json()["items"] == []

    moved = client.patch(
        f"/api/v1/products/{pid}", json={"provider_id": sow["id"]}, headers=owner | {"If-Match": '"1"'}
    )
    assert moved.status_code == 200 and moved.json()["provider_id"] == sow["id"]
    assert (
        client.patch(
            f"/api/v1/products/{pid}", json={"provider_id": None}, headers=owner | {"If-Match": '"2"'}
        ).json()["provider_id"]
        is None
    )
    unknown = client.post(
        "/api/v1/products",
        json=PRODUCT
        | {
            "provider_id": str(new_id()),
            "variants": [{"sku": "X-1", "prices": [{"amount": 1, "currency": "XOF"}]}],
        },
        headers=owner,
    )
    assert unknown.status_code == 404
    assert "catalog.product.updated.v1" in client.uow.event_types()


def _png() -> bytes:
    import io

    from PIL import Image

    out = io.BytesIO()
    Image.new("RGBA", (40, 30), (255, 0, 0, 128)).save(out, "PNG")
    return out.getvalue()


def test_photo_upload_is_served_publicly_and_added_by_patch(client, owner, vendor):
    r = client.post("/api/v1/products/photos", content=_png(), headers=owner | {"Content-Type": "image/png"})
    assert r.status_code == 201, r.text
    url = r.json()["url"]
    assert url.startswith(f"http://testserver/media/products/{SHOP}/") and url.endswith(".jpg")
    served = client.get(url.removeprefix("http://testserver"))  # no token: posts link to it
    assert served.status_code == 200 and served.content[:3] == b"\xff\xd8\xff"
    assert "immutable" in served.headers["cache-control"]
    pid = client.post("/api/v1/products", json=PRODUCT, headers=owner).json()["id"]
    patched = client.patch(
        f"/api/v1/products/{pid}", json={"images": [url]}, headers=owner | {"If-Match": '"1"'}
    )
    assert patched.json()["images"] == [url]
    assert (
        client.post(
            "/api/v1/products/photos", content=_png(), headers=vendor | {"Content-Type": "image/png"}
        ).status_code
        == 403
    )


def test_photo_upload_refuses_what_is_not_a_photo(client, owner):
    bad = client.post(
        "/api/v1/products/photos", content=b"%PDF-1.7", headers=owner | {"Content-Type": "image/jpeg"}
    )
    assert bad.status_code == 422 and bad.json()["code"] == "INVALID_IMAGE"
    pdf = client.post(
        "/api/v1/products/photos", content=b"x", headers=owner | {"Content-Type": "application/pdf"}
    )
    assert pdf.json()["code"] == "INVALID_IMAGE"
    assert client.get("/media/../../etc/passwd").status_code == 404


def test_a_product_has_at_most_four_photos(client, owner):
    four = [f"http://testserver/media/p{i}.jpg" for i in range(4)]
    pid = client.post("/api/v1/products", json=PRODUCT | {"images": four}, headers=owner).json()["id"]
    five = {"images": [*four, "x"]}
    r = client.patch(f"/api/v1/products/{pid}", json=five, headers=owner | {"If-Match": '"1"'})
    assert r.status_code == 422
    assert client.get(f"/api/v1/products/{pid}", headers=owner).json()["images"] == four


def test_a_csv_is_previewed_then_imported_and_vendors_cannot(client, owner, vendor):
    csv_text = "produit;reference;prix_vente\nBoubou;BOU-1;15000\nBoubou;BOU-2;16000\nPagne;;oops\n"
    url = "/api/v1/imports?filename=produits.csv"
    preview = client.post(url, content=csv_text.encode(), headers=owner)
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["applied"] is False and body["errors"] == 1 and body["ok"] is False
    assert body["rows"][-1] == {
        "kind": "products",
        "line": 4,
        "name": "Pagne",
        "action": "error",
        "message": body["rows"][-1]["message"],
    }
    assert body["mappings"]["products"]["prix_vente"] == "prix_vente"

    fixed = csv_text.replace("oops", "9000").encode()
    done = client.post(url + "&apply=true", content=fixed, headers=owner).json()
    assert done["applied"] is True and done["counts"]["products"]["create"] == 3
    listed = client.get("/api/v1/products", headers=owner).json()["items"]
    assert sorted(p["name"] for p in listed) == ["Boubou", "Pagne"]

    assert client.post(url, content=fixed, headers=vendor).status_code == 403
    assert client.post("/api/v1/imports?filename=x.pdf", content=b"x", headers=owner).status_code == 422


def _mp4(seconds: float, timescale: int = 1000) -> bytes:
    import struct

    def box(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I4s", 8 + len(body), kind) + body

    mvhd = struct.pack(">B3xIIII", 0, 0, 0, timescale, int(seconds * timescale)) + b"\0" * 80
    return box(b"ftyp", b"isom\0\0\2\0isom") + box(b"moov", box(b"mvhd", mvhd)) + box(b"mdat", b"\0" * 64)


def test_video_upload_is_served_and_added_by_patch(client, owner, vendor):
    h = owner | {"Content-Type": "video/mp4"}
    r = client.post("/api/v1/products/videos", content=_mp4(12), headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["duration_seconds"] == 12
    url = r.json()["url"].removeprefix("http://testserver")
    assert url.endswith(".mp4")
    full = client.get(url)
    assert full.status_code == 200 and full.headers["content-type"] == "video/mp4"
    pid = client.post("/api/v1/products", json=PRODUCT, headers=owner).json()["id"]
    patched = client.patch(
        f"/api/v1/products/{pid}", json={"video": r.json()["url"]}, headers=owner | {"If-Match": '"1"'}
    )
    assert patched.json()["video"] == r.json()["url"]
    assert client.post(
        "/api/v1/products/videos", content=_mp4(5), headers=vendor | {"Content-Type": "video/mp4"}
    ).status_code in (201, 403)


def test_video_longer_than_15_seconds_or_not_a_video_is_refused(client, owner):
    h = owner | {"Content-Type": "video/mp4"}
    too_long = client.post("/api/v1/products/videos", content=_mp4(30), headers=h)
    assert too_long.status_code == 422 and too_long.json()["code"] == "VIDEO_TOO_LONG"
    assert client.post("/api/v1/products/videos", content=_mp4(15.2), headers=h).status_code == 201
    junk = client.post("/api/v1/products/videos", content=b"%PDF-1.7", headers=h)
    assert junk.status_code == 422 and junk.json()["code"] == "INVALID_VIDEO"
    wrong = client.post(
        "/api/v1/products/videos", content=_mp4(5), headers=owner | {"Content-Type": "image/png"}
    )
    assert wrong.status_code == 422


def test_a_sale_goes_on_one_product_or_on_many_at_once_with_a_name_and_dates(client, owner):
    first = client.post("/api/v1/products", json=PRODUCT, headers=owner).json()
    other = {**PRODUCT, "name": "Bazin", "variants": [{**PRODUCT["variants"][0], "sku": "BAZ-001"}]}
    second = client.post("/api/v1/products", json=other, headers=owner).json()
    assert first["discount"] is None

    sale = {
        "percent": 20,
        "label": "Soldes d'hiver",
        "starts_at": "2027-01-06T00:00:00Z",
        "ends_at": "2027-02-03T00:00:00Z",
    }
    one = client.patch(
        f"/api/v1/products/{first['id']}", json={"discount": sale}, headers=owner | {"If-Match": '"1"'}
    )
    assert one.status_code == 200, one.text
    assert one.json()["discount"]["percent"] == 20 and one.json()["discount"]["label"] == "Soldes d'hiver"
    assert "catalog.product.updated.v1" in [e.TYPE for e in client.uow.published]

    for bad in ({"percent": 0}, {"percent": 95}):
        assert (
            client.patch(
                f"/api/v1/products/{first['id']}", json={"discount": bad}, headers=owner | {"If-Match": '"2"'}
            ).status_code
            == 422
        )
    backwards = {**sale, "starts_at": sale["ends_at"], "ends_at": sale["starts_at"]}
    refused = client.patch(
        f"/api/v1/products/{first['id']}", json={"discount": backwards}, headers=owner | {"If-Match": '"2"'}
    )
    assert refused.status_code == 422 and refused.json()["code"] == "INVALID_DISCOUNT"

    bulk = {"all_products": True, "discount": {"percent": 30, "label": "Black Friday"}}
    done = client.put("/api/v1/products/discounts", json=bulk, headers=owner)
    assert done.status_code == 200 and done.json() == {"updated": 2}
    for p in (first, second):
        got = client.get(f"/api/v1/products/{p['id']}", headers=owner).json()
        assert got["discount"]["percent"] == 30 and got["discount"]["label"] == "Black Friday"

    assert client.put("/api/v1/products/discounts", json={"discount": None}, headers=owner).status_code == 422
    ended = client.put(
        "/api/v1/products/discounts", json={"all_products": True, "discount": None}, headers=owner
    )
    assert ended.json() == {"updated": 2}
    assert client.get(f"/api/v1/products/{second['id']}", headers=owner).json()["discount"] is None
