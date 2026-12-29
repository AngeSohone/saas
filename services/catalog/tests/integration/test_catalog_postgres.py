"""Against a real PostgreSQL (Podman): migrations, repositories, RLS isolation, outbox."""

import pytest
from catalog.application import use_cases as uc
from catalog.domain.model import VariantSpec
from catalog.infrastructure.sql import sql_uow_factory
from catalog.interfaces.cli import MIGRATIONS
from gnango_db.base import make_engine
from gnango_db.migrations import upgrade_head
from gnango_kernel.ids import new_id
from gnango_kernel.money import Currency, Money
from gnango_kernel.permissions import Actor, Role
from gnango_messaging.tables import OutboxMessage
from gnango_testing.containers import service_database
from sqlmodel import Session, select

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def engine(pg_server_url):
    url = service_database(pg_server_url, "catalog")
    upgrade_head(MIGRATIONS, url)
    engine = make_engine(url)
    yield engine
    engine.dispose()


def owner(shop_id):
    return Actor.for_role(new_id(), shop_id, Role.OWNER)


def test_product_roundtrip_rls_and_outbox(engine):
    uow = sql_uow_factory(engine)
    shop_a, shop_b = new_id(), new_id()
    for shop in (shop_a, shop_b):
        uc.OnShopChanged(uow)(
            {
                "id": str(new_id()),
                "type": "account.shop.created.v1",
                "shopid": str(shop),
                "data": {"currency": "XOF", "tax_rate": "18.00"},
            }
        )
    spec = VariantSpec(prices=[Money(25000, Currency.XOF)], sku="WAX-001")
    product = uc.CreateProduct(uow)(owner(shop_a), name="Wax", variants=[spec])
    # the same SKU is allowed in another shop
    uc.CreateProduct(uow)(owner(shop_b), name="Wax", variants=[spec])

    assert uc.LookupProduct(uow)(owner(shop_a), "WAX-001").id == product.id
    assert [p.id for p in uc.ListProducts(uow)(owner(shop_a))] == [product.id]
    with uow(shop_b) as scoped:
        assert scoped.products.get(product.id) is None

    with Session(engine) as s:
        keys = [
            m.routing_key for m in s.exec(select(OutboxMessage)).all() if m.envelope["shopid"] == str(shop_a)
        ]
    assert keys == ["catalog.product.created.v1"]


def test_full_text_search_prefix_accents_typos_and_codes(engine):
    uow = sql_uow_factory(engine)
    shop = new_id()
    uc.OnShopChanged(uow)(
        {
            "id": str(new_id()),
            "type": "account.shop.created.v1",
            "shopid": str(shop),
            "data": {"currency": "XOF", "tax_rate": "18.00"},
        }
    )
    actor = owner(shop)

    def create(name, sku, brand=None, description=None, qr=None, barcode=None):
        spec = VariantSpec(prices=[Money(1000, Currency.XOF)], sku=sku, qr_code=qr, barcode=barcode)
        return uc.CreateProduct(uow)(actor, name=name, brand=brand, description=description, variants=[spec])

    wax = create("Wax hollandais 6 yards", "WAX-HOL-6", brand="Vlisco", description="Tissu 100 % coton")
    creme = create("Crème éclaircissante", "CRM-ECL-1", qr="https://fournisseur.example/p/88123")
    savon = create("Savon noir karité", "SAV-KAR-1", barcode="6191234567897")

    def names(q):
        return [p.name for p in uc.ListProducts(uow)(actor, q=q)]

    assert names("wax") == [wax.name]
    assert names("hol 6") == [wax.name]  # every word is a prefix
    assert names("vlisco") == [wax.name]  # brand
    assert names("coton") == [wax.name]  # description
    assert names("creme eclair") == [creme.name]  # accents ignored in the query...
    assert names("KARITE") == [savon.name]  # ...and in the data
    assert names("vliso") == [wax.name]  # typo tolerated (trigrams)
    assert names("SAV-KAR") == [savon.name]  # SKU prefix
    assert names("6191234567897") == [savon.name]  # barcode
    assert names("https://fournisseur.example/p/88123") == [creme.name]  # QR content
    assert names("zzz") == []
    assert uc.LookupProduct(uow)(actor, "https://fournisseur.example/p/88123").id == creme.id


def test_provider_search(engine):
    uow = sql_uow_factory(engine)
    actor = owner(new_id())
    uc.CreateProvider(uow)(actor, name="Établissements Koné", contact_name="Ibrahim", phone="+2250701020304")
    uc.CreateProvider(uow)(actor, name="Dakar Cosmétiques")
    assert [p.name for p in uc.ListProviders(uow)(actor, q="etablissements")] == ["Établissements Koné"]
    assert [p.name for p in uc.ListProviders(uow)(actor, q="ibrahim")] == ["Établissements Koné"]
    assert [p.name for p in uc.ListProviders(uow)(actor, q="cosmetique")] == ["Dakar Cosmétiques"]


def test_products_filtered_by_main_provider(engine):
    uow = sql_uow_factory(engine)
    shop = new_id()
    uc.OnShopChanged(uow)(
        {
            "id": str(new_id()),
            "type": "account.shop.created.v1",
            "shopid": str(shop),
            "data": {"currency": "XOF", "tax_rate": "18.00"},
        }
    )
    actor = owner(shop)
    kone = uc.CreateProvider(uow)(actor, name="Koné")
    spec = VariantSpec(prices=[Money(1000, Currency.XOF)], sku="PRV-1")
    product = uc.CreateProduct(uow)(actor, name="Wax", variants=[spec], provider_id=kone.id)
    uc.CreateProduct(uow)(
        actor, name="Autre", variants=[VariantSpec(prices=[Money(1, Currency.XOF)], sku="PRV-2")]
    )
    assert uc.GetProduct(uow)(actor, product.id).provider_id == kone.id
    assert [p.id for p in uc.ListProducts(uow)(actor, provider_id=kone.id)] == [product.id]


def test_plan_limits_are_stored_per_shop_and_count_active_products(engine):
    from catalog.domain.model import ProductLimitReached

    uow = sql_uow_factory(engine)
    shop, other = new_id(), new_id()
    for s in (shop, other):
        uc.OnShopChanged(uow)(
            {
                "id": str(new_id()),
                "type": "account.shop.created.v1",
                "shopid": str(s),
                "data": {"currency": "XOF", "tax_rate": "18.00"},
            }
        )
    uc.OnSubscriptionChanged(uow)(
        {
            "id": str(new_id()),
            "type": "account.subscription.changed.v1",
            "shopid": str(shop),
            "aggregateversion": 2,
            "data": {"max_products": 1, "max_storage_mb": 1024},
        }
    )

    def create(s, sku, images=()):
        spec = VariantSpec(prices=[Money(1000, Currency.XOF)], sku=sku)
        return uc.CreateProduct(uow)(owner(s), name=sku, variants=[spec], images=list(images))

    url = f"http://media/products/{shop}/{new_id()}.jpg"
    create(shop, "A", [url])
    create(other, "A")  # the other shop has no limit yet
    create(other, "B")
    with pytest.raises(ProductLimitReached):
        create(shop, "B")
    with uow(shop) as scoped:
        assert scoped.shop_limits.get(shop).max_storage_mb == 1024
        assert scoped.products.count_active() == 1
        assert scoped.products.media_urls() == {url}
    with uow(other) as scoped:
        assert scoped.shop_limits.get(shop) is None  # RLS
        assert scoped.products.count_active() == 2
