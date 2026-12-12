"""The import samples (samples/import) must satisfy the catalog's business rules."""

import csv
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import pytest
from catalog.domain.model import Category, Product, Provider, VariantSpec
from catalog.domain.values import Unit
from gnango_kernel.ids import new_id
from gnango_kernel.money import Currency, Money
from openpyxl import load_workbook

SAMPLES = Path(__file__).resolve().parents[4] / "samples" / "import"
SHOP = new_id()


def read(stem):
    with (SAMPLES / f"{stem}.csv").open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh, delimiter=";"))


def test_categories_are_valid_and_parents_exist():
    rows = read("categories")
    by_name = {}
    for row in rows:  # parents come first in the file
        parent = by_name[row["categorie_parente"]] if row["categorie_parente"] else None
        by_name[row["categorie"]] = Category.create(shop_id=SHOP, name=row["categorie"], parent=parent)
    assert len(by_name) == len(rows)


def test_providers_are_valid():
    for row in read("providers"):
        Provider.create(
            shop_id=SHOP,
            name=row["nom"],
            contact_name=row["contact"] or None,
            phone=row["telephone"] or None,
            email=row["email"] or None,
            address=row["adresse"] or None,
            payment_terms=row["conditions_paiement"] or None,
            lead_time_days=int(row["delai_livraison_jours"]),
            notes=row["notes"] or None,
        )


def test_products_group_into_valid_products_with_qr_codes():
    categories = {r["categorie"] for r in read("categories")}
    providers = {r["nom"] for r in read("providers")}
    grouped = defaultdict(list)
    for row in read("products"):
        assert row["categorie"] in categories and (not row["fournisseur"] or row["fournisseur"] in providers)
        grouped[row["produit"]].append(row)

    products = []
    for name, rows in grouped.items():
        specs = []
        for r in rows:
            attributes = {k: r[k] for k in ("taille", "couleur") if r[k]}
            attributes |= dict(kv.split("=", 1) for kv in r["autres_attributs"].split(";") if kv)
            specs.append(
                VariantSpec(
                    prices=[Money(int(r["prix_vente"]), Currency(r["devise"]))],
                    sku=r["reference"] or None,
                    barcode=r["code_barres"] or None,
                    qr_code=r["qr_code"] or None,
                    attributes=attributes,
                    min_stock=int(r["stock_min"] or 0),
                    active=r["actif"] != "non",
                )
            )
        first = rows[0]
        products.append(
            Product.create(
                shop_id=SHOP,
                name=name,
                variants=specs,
                base_currency=Currency.XOF,
                brand=first["marque"] or None,
                description=first["description"] or None,
                unit=Unit(first["unite"] or "piece"),
                tax_rate=Decimal(first["tva"]) if first["tva"] else None,
            )
        )
    skus = [v.sku.value for p in products for v in p.variants]
    assert len(skus) == len(set(skus))
    qr = [v.qr_code.value for p in products for v in p.variants if v.qr_code]
    assert len(qr) == len(set(qr)) >= 3
    assert any(len(p.variants) == 3 for p in products)  # variants grouped by product name


@pytest.mark.parametrize("stem", ["categories", "providers", "products"])
def test_excel_and_csv_carry_the_same_rows(stem):
    wb = load_workbook(SAMPLES / f"{stem}.xlsx")
    sheet = wb.worksheets[1]
    values = [["" if c is None else str(c) for c in row] for row in sheet.iter_rows(values_only=True)]
    values = [row for row in values if any(row)]  # code columns are text-formatted on blank rows too
    with (SAMPLES / f"{stem}.csv").open(encoding="utf-8-sig", newline="") as fh:
        assert values == list(csv.reader(fh, delimiter=";"))
    assert wb.sheetnames[0] == "Lisez-moi" and wb["Listes"].sheet_state == "hidden"


def test_all_in_one_template_has_every_sheet_and_text_codes():
    wb = load_workbook(SAMPLES / "gnango-modele-import.xlsx")
    assert wb.sheetnames == ["Lisez-moi", "Catégories", "Fournisseurs", "Produits", "Listes"]
    products = wb["Produits"]
    header = [c.value for c in products[1]]
    barcode = products.cell(row=9, column=header.index("code_barres") + 1)
    assert isinstance(barcode.value, str) and barcode.number_format == "@"
    assert products.data_validations.count >= 5
