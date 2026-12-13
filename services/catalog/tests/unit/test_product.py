import pytest
from catalog.domain.model import Category, Product, Provider, VariantSpec
from catalog.domain.values import Barcode, InvalidBarcode, InvalidSku, Sku
from gnango_kernel.errors import AlreadyExists, DomainError
from gnango_kernel.ids import new_id
from gnango_kernel.money import Currency, Money

SHOP = new_id()


def xof(n: int) -> Money:
    return Money(n, Currency.XOF)


def wax(**kw) -> Product:
    defaults = {
        "shop_id": SHOP,
        "name": "Wax Vlisco 6 yards",
        "variants": [VariantSpec(prices=[xof(25000)], sku="wax-001", min_stock=5)],
    }
    return Product.create(**(defaults | kw))


def test_references_are_normalised_and_generated_when_missing():
    assert Sku(" wax-001 ").value == "WAX-001"
    generated = wax(variants=[VariantSpec(prices=[xof(1000)])]).variants[0].sku.value
    assert generated.startswith("WAXV-") and len(generated) == 10
    with pytest.raises(InvalidSku):
        Sku("bad ref with spaces")


def test_ean13_check_digit_is_validated_but_qr_text_is_free():
    assert Barcode("4006381333931").value == "4006381333931"
    with pytest.raises(InvalidBarcode):
        Barcode("4006381333932")
    assert Barcode("https://shop.example/p/42").value


def test_product_needs_a_price_in_the_shop_currency_when_known():
    with pytest.raises(DomainError, match="shop currency XOF"):
        wax(variants=[VariantSpec(prices=[Money(3800, Currency.EUR)], sku="W1")], base_currency=Currency.XOF)
    assert wax(base_currency=Currency.XOF).variants[0].prices[Currency.XOF] == xof(25000)


def test_rejects_negative_prices_and_duplicate_variant_references():
    with pytest.raises(DomainError, match="negative"):
        wax(variants=[VariantSpec(prices=[xof(-1)])])
    with pytest.raises(AlreadyExists):
        wax(variants=[VariantSpec(prices=[xof(1)], sku="A"), VariantSpec(prices=[xof(2)], sku="a")])


def test_creation_and_changes_publish_versioned_events():
    product = wax()
    created = product.pull_events()[0]
    assert created.TYPE == "catalog.product.created.v1"
    assert created.payload()["variants"][0]["sku"] == "WAX-001"
    product.add_variant(VariantSpec(prices=[xof(27000)], sku="WAX-002", attributes={"Couleur": "Bleu"}))
    updated = product.pull_events()[0]
    assert updated.TYPE == "catalog.product.updated.v1" and updated.aggregate_version == 2
    assert product.variants[1].attributes == {"couleur": "Bleu"}


def test_cost_projection_only_reports_real_changes():
    product = wax()
    variant_id = product.variants[0].id
    assert product.record_cost(variant_id, xof(18000)) is True
    assert product.record_cost(variant_id, xof(18000)) is False


def test_categories_have_two_levels():
    top = Category.create(shop_id=SHOP, name="Tissus")
    sub = Category.create(shop_id=SHOP, name="Wax", parent=top)
    with pytest.raises(DomainError, match="two levels"):
        Category.create(shop_id=SHOP, name="Too deep", parent=sub)


def test_a_category_announces_itself_when_created_and_renamed():
    top = Category.create(shop_id=SHOP, name="Cheveux")
    child = Category.create(shop_id=SHOP, name="Mèches", parent=top)
    child.rename("Tresses")
    events = [e for e in child.pull_events()]
    assert [e.TYPE for e in events] == ["catalog.category.upserted.v1"] * 2
    assert events[-1].name == "Tresses" and events[-1].parent_id == top.id
    assert len(top.pull_events()) == 1


def test_provider_validation():
    provider = Provider.create(shop_id=SHOP, name="  Ets  Diallo ", phone="+221771234567", lead_time_days=5)
    assert provider.name == "Ets Diallo"
    with pytest.raises(DomainError):
        provider.update(lead_time_days=400)
