from pathlib import Path

import pytest
from catalog.application import importing as imp
from catalog.application import use_cases as uc
from catalog.domain.model import VariantSpec
from catalog.infrastructure.memory import InMemoryCatalogUow
from gnango_kernel.errors import PermissionDenied
from gnango_kernel.ids import new_id
from gnango_kernel.money import Currency, Money
from gnango_kernel.permissions import Actor, Role

SAMPLES = Path(__file__).resolve().parents[4] / "samples" / "import"
SHOP = new_id()
OWNER = Actor.for_role(new_id(), SHOP, Role.OWNER)
VENDOR = Actor.for_role(new_id(), SHOP, Role.VENDOR)


@pytest.fixture
def uow():
    return InMemoryCatalogUow()


def run(uow, name, data, *, kind=None, apply=True, actor=OWNER, mappings=None):
    if isinstance(data, str):
        data = data.encode()
    return imp.ImportCatalog(uow)(
        actor, tables=imp.read_tables(name, data, kind), mappings=mappings, apply=apply
    )


def listing(uow):
    return uc.ListProducts(uow)(OWNER, q=None, category_id=None, active=None, after=None, limit=100)


def test_the_all_in_one_template_imports_categories_providers_and_products(uow):
    plan, applied = run(
        uow, "gnango-modele-import.xlsx", (SAMPLES / "gnango-modele-import.xlsx").read_bytes()
    )
    assert applied and plan.errors == 0
    assert plan.count("products", "create") >= 8
    products = listing(uow)
    assert any(len(p.variants) == 3 for p in products)  # rows sharing a name are variants
    assert all(p.provider_id for p in products if p.brand == "Vlisco")
    assert plan.opening_stock >= 8  # the template declares stock and cost for its variants


def test_importing_the_same_file_again_updates_instead_of_duplicating(uow):
    data = (SAMPLES / "products.csv").read_bytes()
    run(uow, "categories.csv", (SAMPLES / "categories.csv").read_bytes())
    run(uow, "providers.csv", (SAMPLES / "providers.csv").read_bytes())
    run(uow, "products.csv", data)
    before = len(listing(uow))
    again, applied = run(uow, "products.csv", data)
    assert applied and len(listing(uow)) == before
    assert again.count("products", "create") == 0 and again.count("products", "update") > 0


def test_a_dry_run_writes_nothing_and_reports_every_row(uow):
    plan, applied = run(uow, "products.csv", (SAMPLES / "products.csv").read_bytes(), apply=False)
    assert not applied and plan.count("products", "error") >= 1  # providers are not there yet
    assert listing(uow) == []


def test_one_bad_row_blocks_the_whole_file_with_its_line_number(uow):
    csv_text = "produit;prix_vente;reference\nBon;1000;A-1\nMauvais;abc;A-2\nSans prix;;A-3\n"
    plan, applied = run(uow, "p.csv", csv_text)
    assert not applied and plan.errors == 2 and listing(uow) == []
    assert {(r.line, r.action) for r in plan.results} == {(2, "create"), (3, "error"), (4, "error")}
    assert "not a number" in next(r for r in plan.results if r.line == 3).message


def test_headers_are_recognised_by_synonyms_in_french_or_english_and_comma_files(uow):
    text = 'Product Title,SKU,Price,Currency,Color\nSac,SAC-1,"12,50",EUR,rouge\n'
    plan, applied = run(uow, "export.csv", text.replace("12,50", "12.50"))
    assert not applied  # the shop currency is XOF: a EUR-only variant is refused with a reason
    assert "shop currency" in plan.results[0].message
    _plan, applied = run(uow, "export.csv", 'Title,Seller SKU,Price\nSac,SAC-1,"32 000"\n')
    assert applied and listing(uow)[0].variants[0].prices[Currency.XOF] == Money(32000, Currency.XOF)


def test_a_windows_1252_csv_is_read(uow):
    data = "produit;prix_vente\nPagne éclatant;5000\n".encode("cp1252")
    run(uow, "latin.csv", data)
    assert listing(uow)[0].name == "Pagne éclatant"


def test_existing_products_are_matched_by_reference_and_their_variants_updated(uow):
    uc.CreateProduct(uow)(
        OWNER, name="Wax", variants=[VariantSpec(prices=[Money(25000, Currency.XOF)], sku="WAX-1")]
    )
    plan, applied = run(
        uow, "p.csv", "produit;reference;prix_vente;marque\nWax;WAX-1;30000;Vlisco\nWax;WAX-2;31000;\n"
    )
    assert applied and plan.count("products", "update") == 2 and plan.count("products", "create") == 0
    [product] = listing(uow)
    assert {v.sku.value for v in product.variants} == {"WAX-1", "WAX-2"}
    assert (
        next(v for v in product.variants if v.sku.value == "WAX-1").prices[Currency.XOF].amount_minor == 30000
    )


def test_a_reference_used_twice_in_the_file_for_different_products_is_refused(uow):
    plan, applied = run(uow, "p.csv", "produit;reference;prix_vente\nA;X-1;100\nB;X-1;100\n")
    assert not applied and plan.errors == 1


def test_a_missing_provider_is_an_error_but_a_missing_category_is_created(uow):
    plan, applied = run(uow, "p.csv", "produit;prix_vente;categorie;fournisseur\nA;100;Nouveautés;Inconnu\n")
    assert not applied and "does not exist" in plan.results[0].message
    plan, applied = run(uow, "p.csv", "produit;prix_vente;categorie\nA;100;Nouveautés\n")
    assert applied and [c.name for c in uow.categories.all()] == ["Nouveautés"]


def test_the_owner_can_fix_the_column_mapping(uow):
    text = "Désignation client;Tarif\nSac;4000\n"
    with pytest.raises(imp.InvalidImportFile):  # 'Tarif' is not a known price header, and neither is the name
        run(uow, "x.csv", text, kind="products", apply=False)
    _plan, applied = run(
        uow,
        "x.csv",
        text,
        kind="products",
        mappings={"products": {"Désignation client": "produit", "Tarif": "prix_vente"}},
    )
    assert applied and listing(uow)[0].name == "Sac"


def test_files_that_are_not_importable_are_refused(uow):
    for name, data in (
        ("a.pdf", b"x"),
        ("a.csv", b""),
        ("a.xlsx", b"not excel"),
        ("a.csv", b"foo;bar\n1;2\n"),
    ):
        with pytest.raises(imp.InvalidImportFile):
            run(uow, name, data)


def test_vendors_cannot_import(uow):
    with pytest.raises(PermissionDenied):
        run(uow, "p.csv", "produit;prix_vente\nA;1\n", actor=VENDOR)


def test_two_products_of_the_file_cannot_both_be_an_existing_product(uow):
    uc.CreateProduct(uow)(
        OWNER, name="Wax", variants=[VariantSpec(prices=[Money(25000, Currency.XOF)], sku="WAX-1")]
    )
    plan, applied = run(uow, "p.csv", "produit;reference;prix_vente\nWax renommé;WAX-1;1\nWax;;2\n")
    assert not applied and plan.errors == 1 and "already matched" in plan.results[-1].message


def test_stock_and_purchase_price_go_to_inventory_as_an_event_per_product(uow):
    text = (
        "produit;reference;prix_vente;stock_initial;prix_achat\n"
        "Wax;W-1;30000;12;24 000\nWax;W-2;30000;;\nPagne;P-1;5000;0;\n"
    )
    plan, applied = run(uow, "p.csv", text)
    assert applied and plan.opening_stock == 1  # W-2 and P-1 declare nothing
    events = [e for e in uow.published if e.TYPE == "catalog.product.opening-stock.v1"]
    [event] = events
    [line] = event.lines
    assert line["quantity"] == 12 and line["unit_cost"] == {"amount": 24000, "currency": "XOF"}
    wax = next(p for p in plan.new_products if p.name == "Wax")
    assert line["variant_id"] == str(next(v.id for v in wax.variants if v.sku.value == "W-1"))


def test_a_negative_or_fractional_initial_stock_is_an_error(uow):
    for bad in ("-1", "2.5", "abc"):
        plan, applied = run(uow, "p.csv", f"produit;prix_vente;stock_initial\nA;100;{bad}\n")
        assert not applied and plan.errors == 1
