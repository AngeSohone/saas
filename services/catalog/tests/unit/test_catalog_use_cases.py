from decimal import Decimal

import pytest
from catalog.application import use_cases as uc
from catalog.domain.model import VariantSpec
from catalog.infrastructure.cache import KeyValueProductCache
from catalog.infrastructure.memory import InMemoryCatalogUow
from gnango_kernel.errors import AlreadyExists, PermissionDenied
from gnango_kernel.ids import new_id
from gnango_kernel.money import Currency, Money
from gnango_kernel.permissions import Actor, Role
from gnango_web.cache import InMemoryCache

SHOP = new_id()
OWNER = Actor.for_role(new_id(), SHOP, Role.OWNER)
VENDOR = Actor.for_role(new_id(), SHOP, Role.VENDOR)


def xof(n):
    return Money(n, Currency.XOF)


@pytest.fixture
def uow():
    return InMemoryCatalogUow()


def create(uow, sku="WAX-001", name="Wax"):
    return uc.CreateProduct(uow)(OWNER, name=name, variants=[VariantSpec(prices=[xof(25000)], sku=sku)])


def test_references_are_unique_across_the_shop(uow):
    create(uow)
    with pytest.raises(AlreadyExists):
        create(uow, name="Other product")


def test_vendors_cannot_create_products(uow):
    with pytest.raises(PermissionDenied):
        uc.CreateProduct(uow)(VENDOR, name="X", variants=[VariantSpec(prices=[xof(1)])])


def test_shop_currency_comes_from_the_account_event_projection(uow):
    uc.OnShopChanged(uow)(
        {
            "id": "evt-1",
            "type": "account.shop.created.v1",
            "shopid": str(SHOP),
            "data": {"currency": "XOF", "tax_rate": "18.00"},
        }
    )
    with pytest.raises(Exception, match="shop currency XOF"):
        uc.CreateProduct(uow)(OWNER, name="X", variants=[VariantSpec(prices=[Money(100, Currency.EUR)])])


def stock_changed(variant_id, amount, event_id="evt-9"):
    return {
        "id": event_id,
        "type": "inventory.stock.changed.v1",
        "shopid": str(SHOP),
        "data": {"variant_id": str(variant_id), "avg_cost": {"amount": amount, "currency": "XOF"}},
    }


def test_cost_projection_is_idempotent_and_evicts_the_cache(uow):
    product = create(uow)
    cache = KeyValueProductCache(InMemoryCache())
    get = uc.GetProduct(uow, cache)
    assert get(OWNER, product.id).variants[0].cost_price is None  # now cached

    handler = uc.OnStockChanged(uow, cache)
    handler(stock_changed(product.variants[0].id, 18000))
    handler(stock_changed(product.variants[0].id, 99999))  # redelivery of the same message id: ignored

    refreshed = get(OWNER, product.id)
    assert refreshed.variants[0].cost_price == xof(18000)
    assert refreshed.version == 2


def test_update_evicts_the_cached_product(uow):
    product = create(uow)
    cache = KeyValueProductCache(InMemoryCache())
    uc.GetProduct(uow, cache)(OWNER, product.id)
    uc.UpdateProduct(uow, cache)(
        OWNER, product.id, expected_version=1, name="Wax Hollandais", tax_rate=Decimal("18")
    )
    assert uc.GetProduct(uow, cache)(OWNER, product.id).name == "Wax Hollandais"


def test_lookup_by_reference_or_barcode(uow):
    product = uc.CreateProduct(uow)(
        OWNER,
        name="Lait Vitalait 1L",
        variants=[VariantSpec(prices=[xof(1100)], sku="LAIT-1L", barcode="4006381333931")],
    )
    assert uc.LookupProduct(uow)(VENDOR, "lait-1l").id == product.id
    assert uc.LookupProduct(uow)(VENDOR, "4006381333931").id == product.id


def test_republish_announces_every_product_again_in_batches(uow):
    for i in range(3):
        create(uow, sku=f"R-{i}", name=f"P{i}")
    before = uow.event_types().count("catalog.product.updated.v1")
    assert uc.RepublishProducts(uow, batch=2)(SHOP) == 3
    assert uow.event_types().count("catalog.product.updated.v1") == before + 3
    assert uc.RepublishProducts(uow)(new_id()) == 0  # another shop: nothing


def test_republish_evicts_cached_products_since_their_version_changed(uow):
    cache = KeyValueProductCache(InMemoryCache())
    product = create(uow, sku="C-1", name="Cached")
    cache.put(product)
    uc.RepublishProducts(uow, cache=cache)(SHOP)
    assert cache.get(SHOP, product.id) is None


def shop_event(event_id, product_types, languages=("fr", "en")):
    return {
        "id": event_id,
        "type": "account.shop.created.v1",
        "shopid": str(SHOP),
        "data": {
            "currency": "XOF",
            "tax_rate": "18.00",
            "product_types": product_types,
            "languages": list(languages),
        },
    }


def test_the_shop_types_chosen_by_the_admin_become_categories(uow):
    uc.OnShopChanged(uow)(shop_event("evt-1", ["clothing", "shoes"]))
    cats = uc.ListCategories(uow)(OWNER)
    assert {(c.name, c.product_type) for c in cats} == {("Vêtements", "clothing"), ("Chaussures", "shoes")}
    # a replay or a later update never duplicates them, and a new type adds its category
    uc.OnShopChanged(uow)(shop_event("evt-2", ["clothing", "shoes", "food"]))
    assert sorted(c.product_type for c in uc.ListCategories(uow)(OWNER)) == ["clothing", "food", "shoes"]


def test_categories_are_named_in_the_shop_language(uow):
    uc.OnShopChanged(uow)(shop_event("evt-1", ["clothing"], languages=("en", "fr")))
    assert [c.name for c in uc.ListCategories(uow)(OWNER)] == ["Clothing"]


def test_an_existing_category_of_the_same_name_gets_the_type_instead_of_a_twin(uow):
    uc.CreateCategory(uow)(OWNER, name="Vêtements")
    uc.OnShopChanged(uow)(shop_event("evt-1", ["clothing"]))
    (cat,) = uc.ListCategories(uow)(OWNER)
    assert cat.name == "Vêtements" and cat.product_type == "clothing"


def test_the_owner_makes_a_category_with_its_type_and_unknown_types_are_refused(uow):
    cat = uc.CreateCategory(uow)(OWNER, name="Sacs", product_type="other")
    assert cat.product_type == "other"
    with pytest.raises(Exception, match="unknown product type"):
        uc.CreateCategory(uow)(OWNER, name="Fusées", product_type="spaceships")
    renamed = uc.RenameCategory(uow)(
        OWNER, cat.id, name="Sacs", expected_version=cat.version, product_type="shoes"
    )
    assert renamed.product_type == "shoes"


def test_the_cache_keeps_the_product_video(uow):
    product = create(uow)
    cache = KeyValueProductCache(InMemoryCache())
    url = "https://api.example.com/media/products/a/b.mp4"
    uc.UpdateProduct(uow, cache)(OWNER, product.id, expected_version=1, video=url)
    get = uc.GetProduct(uow, cache)
    get(OWNER, product.id)  # now cached
    assert get(OWNER, product.id).video == url  # served from the cache


def test_a_product_can_be_unpublished_and_republished(uow):
    product = create(uow)
    assert product.published  # visible by default (existing callers, imports)
    changed = uc.UpdateProduct(uow, KeyValueProductCache(InMemoryCache()))(
        OWNER, product.id, expected_version=1, published=False
    )
    assert changed.published is False
    draft = uc.CreateProduct(uow)(
        OWNER, name="Brouillon", variants=[VariantSpec(prices=[xof(500)])], published=False
    )
    assert draft.published is False


def test_a_variant_title_is_kept_cached_and_announced(uow):
    product = uc.CreateProduct(uow)(
        OWNER,
        name="Mèches",
        variants=[VariantSpec(prices=[xof(5000)], title="  Pack de 4 mèches ")],
    )
    assert product.variants[0].title == "Pack de 4 mèches"
    cache = KeyValueProductCache(InMemoryCache())
    uc.GetProduct(uow, cache)(OWNER, product.id)
    assert uc.GetProduct(uow, cache)(OWNER, product.id).variants[0].title == "Pack de 4 mèches"
    assert product.variants[0].snapshot()["title"] == "Pack de 4 mèches"


def test_a_product_can_be_created_with_its_clip(uow):
    url = "https://api.example.com/media/products/a/b.mp4"
    product = uc.CreateProduct(uow)(OWNER, name="Clip", variants=[VariantSpec(prices=[xof(500)])], video=url)
    assert product.video == url
    created = [e for e in uow.published if e.TYPE == "catalog.product.created.v1"][-1]
    assert created.video == url
