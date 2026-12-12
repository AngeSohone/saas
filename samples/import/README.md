# Import samples (Excel and CSV)

Sample files for importing a shop's catalogue: categories, providers and products. They describe a fictitious boutique in Abidjan that sells in XOF. Every sample row is checked against the catalog's business rules by `services/catalog/tests/unit/test_import_samples.py`, so the samples can't drift from what Gnango accepts.

| File | Content |
|---|---|
| `gnango-modele-import.xlsx` | All-in-one template: *Lisez-moi* (column help), *Catégories*, *Fournisseurs*, *Produits*. The category and provider drop-downs read the other sheets. |
| `categories.xlsx` / `categories.csv` | 10 categories on two levels (Textile > Wax…) |
| `providers.xlsx` / `providers.csv` | 4 providers (CI, SN, BF, TG) |
| `products.xlsx` / `products.csv` | 14 rows → 10 products, including one with 3 colour variants and one with 3 size variants |

Regenerate after changing columns or data: `make import-samples`. Never edit the files by hand: `generate.py` is the source.

## Format

- **CSV:** `;` separator, UTF-8 with BOM, which is what Excel in French opens and saves by default. The import also accepts `,` and Windows-1252 (requirement IMP-02).
- **XLSX:**
  - Required headers are red; each header has a comment explaining it.
  - Drop-down lists cover unit, currency, active, category and provider.
  - Codes (reference, barcode, QR code, phone) are stored as text, so Excel never shows a barcode as `6,19E+12`.
- **Headers** are French. The importer also maps synonyms (*Prix de vente*, *PV*, *Price*, *SKU*, *EAN*, *QR*…), and the owner confirms the mapping before anything is saved.
- **Matching:** re-importing updates rows instead of duplicating them. Rows match on reference, then barcode, then product name.

## Products: one row per variant

Rows with the same `produit` are variants of one product (`taille`, `couleur` and `autres_attributs`, written as `cle=valeur; cle=valeur`). Product-level columns (category, brand, description, unit, VAT) are read from the product's first row.

| Column | Required | Notes |
|---|---|---|
| `produit` | yes | Product name |
| `reference` | | SKU; generated from the name when empty; unique in the shop |
| `code_barres` | | EAN-8/13, UPC-A, GTIN-14 (check digit verified) or an internal code |
| `qr_code` | | **Content of the QR code stuck on the item:** a supplier code (`KONE-WAX-000123`), a URL or a lot label. Unique in the shop. Scanning it at the POS finds the variant (`GET /api/v1/products/lookup?code=…`). If empty, the label Gnango prints (`GET /api/v1/products/{id}/variants/{variant_id}/qrcode`, SVG or PNG) encodes the reference instead. |
| `prix_vente` | yes | Price including tax, in the shop currency. XOF has no decimals; EUR/USD like `12,50`. UEMOA shops sell in XOF only. |
| `devise` | yes | `XOF`, `EUR` or `USD` |
| `prix_achat` | | Unit cost; values the initial stock and becomes the average cost. Only owners see it. |
| `stock_initial` | | Creates a stock adjustment at the shop's default location |
| `stock_min` | | Low-stock alert threshold |
| `fournisseur` | | Provider name (existing or from the providers file) |
| `tva` | | % rate; empty = shop rate (18 % in UEMOA) |
| `actif` | | `oui` / `non` |

The column descriptions for categories and providers are in the *Lisez-moi* sheet of each workbook.
