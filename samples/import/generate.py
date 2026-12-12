"""Generate the Excel/CSV import samples: `make import-samples` (uv run python samples/import/generate.py).

One source of truth for both formats. CSV: `;` separator and UTF-8 with BOM, which is what Excel in French
opens and saves by default. XLSX: a data sheet per entity, a "Lisez-moi" sheet, drop-down lists, and codes
stored as text so Excel never turns a barcode into 6,19E+12.
"""

from __future__ import annotations

import csv
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.worksheet import Worksheet

HERE = Path(__file__).resolve().parent

# --- columns: (header, required, help) --------------------------------------------------------------------
CATEGORY_COLUMNS = [
    ("categorie", True, "Nom de la catégorie (unique)"),
    ("categorie_parente", False, "Nom d'une catégorie de ce fichier ; vide = catégorie principale"),
]
PROVIDER_COLUMNS = [
    ("nom", True, "Nom du fournisseur (unique)"),
    ("contact", False, "Personne à contacter"),
    ("telephone", False, "Format international conseillé : +225 07 00 00 00 01"),
    ("email", False, ""),
    ("adresse", False, ""),
    ("conditions_paiement", False, "Ex. comptant, 30 jours"),
    ("delai_livraison_jours", False, "Nombre de jours entre commande et livraison (défaut 7)"),
    ("notes", False, ""),
    ("actif", False, "oui / non (défaut oui)"),
]
PRODUCT_COLUMNS = [
    (
        "produit",
        True,
        "Nom du produit. Plusieurs lignes avec le même nom = plusieurs variantes (taille, couleur)",
    ),
    ("categorie", False, "Nom d'une catégorie existante ou du fichier catégories"),
    ("marque", False, ""),
    ("description", False, ""),
    ("unite", False, "piece, kg, l, m ou pack (défaut piece)"),
    ("reference", False, "Référence (SKU) unique : lettres, chiffres, - _ . / ; générée si vide"),
    ("code_barres", False, "EAN-13 / EAN-8 / UPC (clé de contrôle vérifiée)"),
    (
        "qr_code",
        False,
        "Contenu du QR code collé sur l'article (code fournisseur, lien...). "
        "Vide : l'étiquette imprimée par Gnango contient la référence",
    ),
    ("taille", False, "Attribut de variante"),
    ("couleur", False, "Attribut de variante"),
    ("autres_attributs", False, "Autres attributs : cle=valeur; cle=valeur"),
    (
        "prix_vente",
        True,
        "Prix de vente TTC dans la devise de la boutique (XOF sans décimales ; EUR/USD : 12,50)",
    ),
    ("devise", True, "XOF (UEMOA), EUR ou USD"),
    ("prix_achat", False, "Coût unitaire : valorise le stock initial (visible des propriétaires seulement)"),
    ("stock_initial", False, "Quantité en stock aujourd'hui (crée un ajustement de stock)"),
    ("stock_min", False, "Alerte quand le stock disponible descend à ce niveau"),
    ("fournisseur", False, "Nom d'un fournisseur existant ou du fichier fournisseurs"),
    ("tva", False, "Taux en % ; vide = taux de la boutique (18 % dans l'UEMOA)"),
    ("actif", False, "oui / non (défaut oui)"),
]
TEXT_COLUMNS = {"reference", "code_barres", "qr_code", "telephone"}

# --- sample data: a boutique in Abidjan (XOF) -------------------------------------------------------------
CATEGORIES = [
    ["Textile", ""],
    ["Wax", "Textile"],
    ["Bazin", "Textile"],
    ["Prêt-à-porter", "Textile"],
    ["Cosmétiques", ""],
    ["Soins du visage", "Cosmétiques"],
    ["Savons et gels douche", "Cosmétiques"],
    ["Cheveux", "Cosmétiques"],
    ["Épicerie", ""],
    ["Accessoires téléphone", ""],
]

PROVIDERS = [
    [
        "Établissements Koné et Fils",
        "Ibrahim Koné",
        "+225 07 00 00 00 01",
        "contact@kone-textile.example",
        "Marché d'Adjamé, Abidjan",
        "30 jours",
        5,
        "Livre le mardi",
        "oui",
    ],
    [
        "Dakar Cosmétiques",
        "Aminata Sow",
        "+221 77 000 00 02",
        "commandes@dakar-cosmetiques.example",
        "Dakar, Sénégal",
        "comptant",
        10,
        "",
        "oui",
    ],
    [
        "Karité du Faso",
        "Salif Ouédraogo",
        "+226 70 00 00 03",
        "",
        "Bobo-Dioulasso, Burkina Faso",
        "50 % à la commande",
        14,
        "Beurre et savons artisanaux",
        "oui",
    ],
    [
        "Mobile Plus Distribution",
        "Kossi Mensah",
        "+228 90 00 00 04",
        "ventes@mobileplus.example",
        "Lomé, Togo",
        "comptant",
        3,
        "",
        "oui",
    ],
]


def ean13(body12: str) -> str:
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body12)))
    return body12 + str((10 - total % 10) % 10)


P = {"devise": "XOF", "actif": "oui"}
PRODUCTS = [
    # Wax: one product, three variants by colour; supplier QR codes on the bales
    P
    | dict(
        produit="Wax hollandais 6 yards",
        categorie="Wax",
        marque="Vlisco",
        description="Pagne wax 100 % coton, 6 yards",
        reference="WAX-VL-6Y-BLEU",
        couleur="bleu",
        qr_code="KONE-WAX-000123",
        prix_vente=32000,
        prix_achat=24000,
        stock_initial=12,
        stock_min=3,
        fournisseur="Établissements Koné et Fils",
    ),
    P
    | dict(
        produit="Wax hollandais 6 yards",
        categorie="Wax",
        marque="Vlisco",
        description="Pagne wax 100 % coton, 6 yards",
        reference="WAX-VL-6Y-ROUGE",
        couleur="rouge",
        qr_code="KONE-WAX-000124",
        prix_vente=32000,
        prix_achat=24000,
        stock_initial=8,
        stock_min=3,
        fournisseur="Établissements Koné et Fils",
    ),
    P
    | dict(
        produit="Wax hollandais 6 yards",
        categorie="Wax",
        marque="Vlisco",
        description="Pagne wax 100 % coton, 6 yards",
        reference="WAX-VL-6Y-VERT",
        couleur="vert",
        qr_code="KONE-WAX-000125",
        prix_vente=32000,
        prix_achat=24000,
        stock_initial=5,
        stock_min=3,
        fournisseur="Établissements Koné et Fils",
    ),
    P
    | dict(
        produit="Bazin riche",
        categorie="Bazin",
        description="Bazin teint, vendu au mètre",
        unite="m",
        reference="BAZ-RICHE",
        prix_vente=6500,
        prix_achat=4500,
        stock_initial=40,
        stock_min=10,
        fournisseur="Établissements Koné et Fils",
    ),
    # Ready-to-wear: size x colour variants, reference left empty -> generated
    P
    | dict(
        produit="Chemise en wax homme",
        categorie="Prêt-à-porter",
        taille="M",
        couleur="bleu",
        prix_vente=15000,
        prix_achat=9000,
        stock_initial=4,
        stock_min=1,
    ),
    P
    | dict(
        produit="Chemise en wax homme",
        categorie="Prêt-à-porter",
        taille="L",
        couleur="bleu",
        prix_vente=15000,
        prix_achat=9000,
        stock_initial=6,
        stock_min=1,
    ),
    P
    | dict(
        produit="Chemise en wax homme",
        categorie="Prêt-à-porter",
        taille="XL",
        couleur="bleu",
        prix_vente=16000,
        prix_achat=9500,
        stock_initial=2,
        stock_min=1,
    ),
    # Cosmetics: retail barcodes, one QR code that is a supplier URL
    P
    | dict(
        produit="Crème éclaircissante",
        categorie="Soins du visage",
        marque="Clair Teint",
        reference="CRM-CT-250",
        code_barres=ean13("619123456789"),
        autres_attributs="contenance=250 ml",
        qr_code="https://dakar-cosmetiques.example/p/88123",
        prix_vente=4500,
        prix_achat=3000,
        stock_initial=24,
        stock_min=6,
        fournisseur="Dakar Cosmétiques",
    ),
    P
    | dict(
        produit="Savon noir au karité",
        categorie="Savons et gels douche",
        marque="Karité du Faso",
        reference="SAV-KAR-200",
        code_barres=ean13("619765432101"),
        autres_attributs="poids=200 g",
        prix_vente=1500,
        prix_achat=800,
        stock_initial=60,
        stock_min=15,
        fournisseur="Karité du Faso",
    ),
    P
    | dict(
        produit="Beurre de karité pur",
        categorie="Cheveux",
        marque="Karité du Faso",
        unite="kg",
        reference="KAR-BEURRE-KG",
        prix_vente=5000,
        prix_achat=3200,
        stock_initial=10,
        stock_min=2,
        fournisseur="Karité du Faso",
    ),
    # Grocery sold by weight / pack
    P
    | dict(
        produit="Attiéké sec",
        categorie="Épicerie",
        unite="kg",
        reference="ATK-SEC-KG",
        prix_vente=1200,
        prix_achat=800,
        stock_initial=25,
        stock_min=5,
    ),
    P
    | dict(
        produit="Eau minérale 1,5 L (pack de 6)",
        categorie="Épicerie",
        unite="pack",
        reference="EAU-15-P6",
        code_barres=ean13("619000111222"),
        prix_vente=3000,
        prix_achat=2300,
        stock_initial=30,
        stock_min=10,
        tva="9",
    ),
    # Electronics: QR code = manufacturer serial label
    P
    | dict(
        produit="Chargeur USB-C 20 W",
        categorie="Accessoires téléphone",
        marque="VoltPro",
        reference="CHG-USBC-20W",
        code_barres=ean13("690123456780"),
        qr_code="VOLTPRO:CHG20:LOT2026-11",
        prix_vente=7500,
        prix_achat=4000,
        stock_initial=15,
        stock_min=5,
        fournisseur="Mobile Plus Distribution",
    ),
    P
    | dict(
        produit="Écouteurs Bluetooth",
        categorie="Accessoires téléphone",
        marque="VoltPro",
        reference="ECO-BT-01",
        couleur="noir",
        prix_vente=12000,
        prix_achat=7000,
        stock_initial=0,
        stock_min=3,
        fournisseur="Mobile Plus Distribution",
        actif="non",
    ),
]


def rows(columns: list[tuple[str, bool, str]], records: list) -> list[list]:
    if records and isinstance(records[0], dict):
        return [[r.get(name, "") for name, _, _ in columns] for r in records]
    return records


# --- writers ----------------------------------------------------------------------------------------------
def write_csv(path: Path, columns: list[tuple[str, bool, str]], data: list[list]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh, delimiter=";")
        writer.writerow([name for name, _, _ in columns])
        writer.writerows(data)


HEADER = PatternFill("solid", fgColor="1F6F5C")
REQUIRED = PatternFill("solid", fgColor="B5462B")


def fill_sheet(ws: Worksheet, columns: list[tuple[str, bool, str]], data: list[list]) -> None:
    ws.append([name for name, _, _ in columns])
    for idx, (name, required, help_text) in enumerate(columns, start=1):
        cell = ws.cell(row=1, column=idx)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = REQUIRED if required else HEADER
        cell.alignment = Alignment(vertical="center")
        if help_text:
            from openpyxl.comments import Comment

            cell.comment = Comment(help_text, "Gnango")
        width = max(len(name), *(len(str(r[idx - 1])) for r in data)) if data else len(name)
        ws.column_dimensions[get_column_letter(idx)].width = min(max(width + 2, 10), 50)
    for record in data:
        ws.append(record)
    for idx, (name, _, _) in enumerate(columns, start=1):
        if name in TEXT_COLUMNS:
            for row in range(2, 2001):  # keep codes as text when the user adds rows
                ws.cell(row=row, column=idx).number_format = "@"
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


def dropdown(ws: Worksheet, columns: list[tuple[str, bool, str]], column: str, formula: str) -> None:
    idx = [name for name, _, _ in columns].index(column) + 1
    letter = get_column_letter(idx)
    dv = DataValidation(type="list", formula1=formula, allow_blank=True, showErrorMessage=False)
    ws.add_data_validation(dv)
    dv.add(f"{letter}2:{letter}2000")


def readme(ws: Worksheet, sections: list[tuple[str, list[tuple[str, bool, str]]]]) -> None:
    ws.title = "Lisez-moi"
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 14
    ws.column_dimensions["C"].width = 100
    lines = [
        ["Modèle d'import Gnango"],
        [
            "Remplissez les onglets puis importez le fichier dans Gnango (Paramètres > Importer). Les lignes d'exemple "
            "peuvent être supprimées. Les en-têtes en rouge sont obligatoires."
        ],
        [
            "Gnango reconnaît aussi d'autres noms de colonnes (Prix de vente, PV, Price, SKU, EAN, QR...) : vous pourrez "
            "vérifier l'association des colonnes avant de valider."
        ],
        [
            "Un nouvel import met à jour les produits existants (recherche par référence, puis code-barres, puis nom) "
            "au lieu de créer des doublons. Rien n'est enregistré si une ligne contient une erreur."
        ],
        [],
    ]
    for line in lines:
        ws.append(line)
    ws["A1"].font = Font(bold=True, size=14)
    for title, columns in sections:
        ws.append([])
        ws.append([title])
        ws.cell(row=ws.max_row, column=1).font = Font(bold=True, size=12)
        ws.append(["Colonne", "Obligatoire", "Description"])
        for cell in ws[ws.max_row]:
            cell.font = Font(bold=True)
        for name, required, help_text in columns:
            ws.append([name, "oui" if required else "", help_text])
    for row in ws.iter_rows():
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")


def lists_sheet(wb: Workbook) -> None:
    ws = wb.create_sheet("Listes")
    for col, values in enumerate(
        (["piece", "kg", "l", "m", "pack"], ["XOF", "EUR", "USD"], ["oui", "non"]), start=1
    ):
        for row, value in enumerate(values, start=1):
            ws.cell(row=row, column=col, value=value)
    ws.sheet_state = "hidden"


def product_dropdowns(ws: Worksheet, categories: str, providers: str) -> None:
    dropdown(ws, PRODUCT_COLUMNS, "unite", "Listes!$A$1:$A$5")
    dropdown(ws, PRODUCT_COLUMNS, "devise", "Listes!$B$1:$B$3")
    dropdown(ws, PRODUCT_COLUMNS, "actif", "Listes!$C$1:$C$2")
    dropdown(ws, PRODUCT_COLUMNS, "categorie", categories)
    dropdown(ws, PRODUCT_COLUMNS, "fournisseur", providers)


def main() -> None:
    categories = rows(CATEGORY_COLUMNS, CATEGORIES)
    providers = rows(PROVIDER_COLUMNS, PROVIDERS)
    products = rows(PRODUCT_COLUMNS, PRODUCTS)
    entities = [
        ("categories", "Catégories", CATEGORY_COLUMNS, categories),
        ("providers", "Fournisseurs", PROVIDER_COLUMNS, providers),
        ("products", "Produits", PRODUCT_COLUMNS, products),
    ]
    for stem, _, columns, data in entities:
        write_csv(HERE / f"{stem}.csv", columns, data)

    # one workbook per entity
    for stem, title, columns, data in entities:
        wb = Workbook()
        readme(wb.active, [(title, columns)])
        fill_sheet(wb.create_sheet(title), columns, data)
        lists_sheet(wb)
        if stem == "products":
            ws = wb[title]
            names = sorted({r[0] for r in categories})
            providers_names = sorted({r[0] for r in providers})
            lists = wb["Listes"]
            for row, value in enumerate(names, start=1):
                lists.cell(row=row, column=4, value=value)
            for row, value in enumerate(providers_names, start=1):
                lists.cell(row=row, column=5, value=value)
            product_dropdowns(ws, f"Listes!$D$1:$D${len(names)}", f"Listes!$E$1:$E${len(providers_names)}")
        if stem == "providers":
            dropdown(wb[title], PROVIDER_COLUMNS, "actif", "Listes!$C$1:$C$2")
        if stem == "categories":
            dropdown(wb[title], CATEGORY_COLUMNS, "categorie_parente", "Catégories!$A$2:$A$500")
        wb.active = 1
        wb.save(HERE / f"{stem}.xlsx")

    # all-in-one template: drop-downs read the other sheets, so new categories/providers appear at once
    wb = Workbook()
    readme(wb.active, [(title, columns) for _, title, columns, _ in entities])
    for _, title, columns, data in entities:
        fill_sheet(wb.create_sheet(title), columns, data)
    lists_sheet(wb)
    dropdown(wb["Catégories"], CATEGORY_COLUMNS, "categorie_parente", "Catégories!$A$2:$A$500")
    dropdown(wb["Fournisseurs"], PROVIDER_COLUMNS, "actif", "Listes!$C$1:$C$2")
    product_dropdowns(wb["Produits"], "Catégories!$A$2:$A$500", "Fournisseurs!$A$2:$A$500")
    wb.save(HERE / "gnango-modele-import.xlsx")
    print("written:", ", ".join(sorted(p.name for p in HERE.iterdir() if p.suffix in {".csv", ".xlsx"})))


if __name__ == "__main__":
    main()
