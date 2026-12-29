from datetime import UTC, datetime, timedelta

import pytest
from catalog.application import importing as imp
from catalog.application import use_cases as uc
from catalog.application.media import UploadProductPhoto
from catalog.domain.model import ProductLimitReached, StorageLimitReached, VariantSpec
from catalog.infrastructure.media import MemoryMediaStore
from catalog.infrastructure.memory import InMemoryCatalogUow
from gnango_kernel.clock import FixedClock
from gnango_kernel.ids import new_id
from gnango_kernel.money import Currency, Money
from gnango_kernel.permissions import Actor, Role

SHOP = new_id()
OWNER = Actor.for_role(new_id(), SHOP, Role.OWNER)
MB = 1024 * 1024


@pytest.fixture
def uow():
    return InMemoryCatalogUow()


def plan(uow, *, max_products=None, max_storage_mb=None, version=1, event_id=None):
    uc.OnSubscriptionChanged(uow)(
        {
            "id": event_id or f"evt-{version}",
            "type": "account.subscription.changed.v1",
            "shopid": str(SHOP),
            "aggregateversion": version,
            "data": {"plan": "starter", "max_products": max_products, "max_storage_mb": max_storage_mb},
        }
    )


def create(uow, sku):
    return uc.CreateProduct(uow)(
        OWNER, name=sku, variants=[VariantSpec(prices=[Money(1000, Currency.XOF)], sku=sku)]
    )


def test_without_a_plan_event_the_shop_is_not_limited(uow):
    for i in range(3):
        create(uow, f"P-{i}")


def test_the_plan_caps_active_products_and_archiving_makes_room(uow):
    plan(uow, max_products=2)
    first = create(uow, "P-1")
    create(uow, "P-2")
    with pytest.raises(ProductLimitReached) as refused:
        create(uow, "P-3")
    assert refused.value.code == "PRODUCT_LIMIT_REACHED"
    archived = uc.ArchiveProduct(uow)(OWNER, first.id, expected_version=first.version)
    create(uow, "P-3")
    with pytest.raises(ProductLimitReached):  # taking it out of the archive needs room again
        uc.UpdateProduct(uow)(OWNER, first.id, expected_version=archived.version, active=True)


def test_an_older_plan_event_arriving_late_is_ignored(uow):
    plan(uow, max_products=1, version=3)
    plan(uow, max_products=None, version=2)
    create(uow, "P-1")
    with pytest.raises(ProductLimitReached):
        create(uow, "P-2")
    plan(uow, max_products=None, version=4)  # upgrade: unlimited
    create(uow, "P-2")


def test_an_import_beyond_the_cap_writes_nothing(uow):
    plan(uow, max_products=2)
    create(uow, "A")
    with pytest.raises(ProductLimitReached):
        imp.ImportCatalog(uow)(
            OWNER,
            tables=imp.read_tables("p.csv", b"produit;reference;prix_vente\nB;B;1000\nC;C;1000\n", None),
            mappings=None,
            apply=True,
        )
    assert uow.products.count_active() == 1
    # updating the existing product and adding one fits
    _plan, applied = imp.ImportCatalog(uow)(
        OWNER,
        tables=imp.read_tables("p.csv", b"produit;reference;prix_vente\nA;A;2000\nB;B;1000\n", None),
        mappings=None,
        apply=True,
    )
    assert applied and uow.products.count_active() == 2


def test_storage_counts_photos_in_use_and_recent_uploads_only(uow):
    plan(uow, max_storage_mb=2)
    store = MemoryMediaStore()
    now = datetime.now(UTC)
    upload = UploadProductPhoto(store, lambda data: data, uow, FixedClock(now))
    store.put(f"products/{SHOP}/{new_id()}.jpg", b"x" * MB, "image/jpeg")  # just uploaded
    upload(OWNER, b"y" * (MB // 2))
    with pytest.raises(StorageLimitReached) as refused:
        upload(OWNER, b"z" * MB)
    assert refused.value.code == "STORAGE_LIMIT_REACHED"
    # a day later, photos no product uses no longer count
    UploadProductPhoto(store, lambda data: data, uow, FixedClock(now + timedelta(days=2)))(OWNER, b"z" * MB)


def test_a_photo_used_by_a_product_keeps_counting(uow):
    plan(uow, max_storage_mb=1)
    store = MemoryMediaStore()
    url = store.put(f"products/{SHOP}/{new_id()}.jpg", b"x" * MB, "image/jpeg")
    product = create(uow, "P-1")
    uc.UpdateProduct(uow)(OWNER, product.id, expected_version=product.version, images=[url])
    later = FixedClock(datetime.now(UTC) + timedelta(days=30))
    with pytest.raises(StorageLimitReached):
        UploadProductPhoto(store, lambda data: data, uow, later)(OWNER, b"y")
