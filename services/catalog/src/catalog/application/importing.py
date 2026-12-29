"""Import categories, providers and products from a CSV or Excel file (IMP-02).

Any reasonable file works: headers are matched by synonyms (French or English, accents and case ignored) and
the owner can fix the mapping. The file is first *planned* against what the shop already has (nothing is
written): every row becomes create / update / skip / error, with its line number. Only a plan without any
error can be applied, and it is applied in one transaction (all or nothing).

Matching, so that importing again updates instead of duplicating: a product is found by the reference (SKU),
then the barcode or QR code of one of its rows, then its exact name; inside it, a variant by reference, then
barcode, then identical attributes. Rows sharing a product name are the variants of one product.

`stock_initial` and `prix_achat` (opening stock and purchase cost) are not catalog data: they are sent to
the inventory service with the import (`catalog.product.opening-stock.v1`), which applies them to variants
that never had a stock movement, in the shop's default location. Importing a file again never adds stock
twice.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

from gnango_kernel.errors import DomainError
from gnango_kernel.money import Currency, Money
from gnango_kernel.permissions import Actor, Permission

from catalog.application.limits import ensure_product_room
from catalog.application.ports import ProductCache, UowFactory
from catalog.domain.events import ProductOpeningStock
from catalog.domain.model import Category, Product, Provider, VariantSpec
from catalog.domain.values import Unit

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_ROWS = 2000  # synchronous import; larger files should be split (a background job is a later step)

CREATE, UPDATE, SKIP, ERROR = "create", "update", "skip", "error"


class InvalidImportFile(DomainError):
    code = "INVALID_IMPORT_FILE"


# --- headers -----------------------------------------------------------------------------------------------
def fold(text: str) -> str:
    """Lower case, no accents, every run of non-alphanumerics becomes `_`."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "_", plain).strip("_")


FIELDS: dict[str, dict[str, tuple[str, ...]]] = {
    "categories": {
        "categorie": ("categorie", "category", "nom", "name", "famille", "rayon"),
        "categorie_parente": ("categorie_parente", "parent", "parent_category", "categorie_mere"),
    },
    "providers": {
        "nom": ("nom", "name", "fournisseur", "supplier", "provider", "vendor", "raison_sociale"),
        "contact": ("contact", "contact_name", "personne", "interlocuteur"),
        "telephone": ("telephone", "tel", "phone", "mobile", "whatsapp"),
        "email": ("email", "e_mail", "mail", "courriel"),
        "adresse": ("adresse", "address"),
        "conditions_paiement": ("conditions_paiement", "payment_terms", "paiement"),
        "delai_livraison_jours": ("delai_livraison_jours", "delai_livraison", "delai", "lead_time"),
        "notes": ("notes", "note", "remarques", "comment", "comments"),
        "actif": ("actif", "active"),
    },
    "products": {
        "produit": (
            "produit",
            "nom",
            "nom_du_produit",
            "name",
            "product",
            "product_name",
            "product_title",
            "title",
            "titre",
            "designation",
            "article",
            "libelle",
        ),
        "categorie": ("categorie", "category", "famille", "rayon"),
        "marque": ("marque", "brand"),
        "description": ("description", "desc", "details"),
        "unite": ("unite", "unit"),
        "reference": ("reference", "ref", "sku", "seller_sku", "sku_id", "code_article", "code"),
        "code_barres": ("code_barres", "code_barre", "codebarres", "barcode", "ean", "gtin", "upc"),
        "qr_code": ("qr_code", "qr"),
        "taille": ("taille", "size"),
        "couleur": ("couleur", "color", "colour"),
        "autres_attributs": ("autres_attributs", "attributs", "attributes"),
        "prix_vente": (
            "prix_vente",
            "prix_de_vente",
            "prix",
            "pv",
            "price",
            "sale_price",
            "selling_price",
            "retail_price",
        ),
        "devise": ("devise", "currency", "monnaie"),
        "prix_achat": ("prix_achat", "prix_d_achat", "pa", "cost", "cost_price", "purchase_price"),
        "stock_initial": ("stock_initial", "stock", "quantite", "quantity", "qty", "inventory"),
        "stock_min": ("stock_min", "stock_minimum", "seuil", "min_stock", "reorder_level"),
        "fournisseur": ("fournisseur", "supplier", "provider", "vendor"),
        "tva": ("tva", "vat", "tax", "tax_rate"),
        "actif": ("actif", "active"),
    },
}
REQUIRED = {"categories": "categorie", "providers": "nom", "products": "produit"}
SHEETS = {"categories": "categories", "providers": "fournisseurs", "products": "produits"}


@dataclass
class Table:
    kind: str
    headers: list[str]
    rows: list[dict[str, str]]  # keyed by the file's own headers
    first_line: int = 2  # the file's line of the first row (headers are line 1)


def automap(kind: str, headers: list[str]) -> dict[str, str]:
    """header -> field, first header wins a field; unmatched headers are left out."""
    mapping: dict[str, str] = {}
    taken: set[str] = set()
    for header in headers:
        key = fold(header)
        for field_name, synonyms in FIELDS[kind].items():
            if field_name not in taken and key in synonyms:
                mapping[header] = field_name
                taken.add(field_name)
                break
    return mapping


def detect_kind(headers: list[str]) -> str | None:
    folded = {fold(h) for h in headers}
    if folded & set(FIELDS["products"]["prix_vente"]) or folded & {"produit", "product", "sku", "reference"}:
        return "products"
    if folded & {"categorie_parente", "parent_category"}:
        return "categories"
    if folded & {"telephone", "phone", "email", "contact", "adresse", "address"}:
        return "providers"
    if folded & set(FIELDS["categories"]["categorie"]):
        return "categories"
    return None


# --- reading files -----------------------------------------------------------------------------------------
def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _csv_rows(data: bytes) -> list[list[str]]:
    text = _decode(data)
    sample = text[:4096]
    delimiter = ";" if sample.count(";") >= sample.count(",") else ","
    return [list(r) for r in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)]


def _table(kind: str | None, raw: list[list[Any]], *, name_hint: str | None = None) -> Table | None:
    raw = [["" if c is None else str(c).strip() for c in row] for row in raw]
    raw = [r for r in raw if any(r)]
    if not raw:
        return None
    headers = [h for h in raw[0]]
    kind = kind or detect_kind(headers)
    if kind is None:
        raise InvalidImportFile(
            f"cannot tell what '{name_hint or 'this file'}' contains: expected a column such as "
            "'produit', 'nom' or 'categorie'"
        )
    width = len(headers)
    rows = [dict(zip(headers, (r + [""] * width)[:width], strict=False)) for r in raw[1:]]
    return Table(kind, headers, rows)


def read_tables(filename: str, data: bytes, kind: str | None = None) -> list[Table]:
    """CSV: one table (`kind` or detected from the headers). Excel: the sheets named like Gnango's template
    (Catégories, Fournisseurs, Produits) or, failing that, the first sheet."""
    if len(data) > MAX_FILE_BYTES:
        raise InvalidImportFile("the file is larger than 10 MB")
    if not data.strip():
        raise InvalidImportFile("the file is empty")
    name = filename.lower()
    if name.endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook  # heavy import, only for Excel files

        try:
            book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as e:  # corrupt or not an Excel file
            raise InvalidImportFile("this is not a readable .xlsx file") from e
        sheets = [s for s in book.worksheets if s.sheet_state == "visible"]
        by_kind = {k: s for s in sheets for k, label in SHEETS.items() if fold(s.title) == label}
        chosen = (
            [(k, s) for k, s in by_kind.items() if kind in (None, k)]
            if by_kind
            else [(kind, sheets[0])]
            if sheets
            else []
        )
        tables = [
            t
            for k, s in chosen
            if (t := _table(k, [list(r) for r in s.iter_rows(values_only=True)], name_hint=s.title))
        ]
    elif name.endswith((".csv", ".txt")):
        table = _table(kind, _csv_rows(data), name_hint=filename)
        tables = [table] if table else []
    else:
        raise InvalidImportFile("send a .csv or .xlsx file")
    if not tables:
        raise InvalidImportFile("no rows found in the file")
    if sum(len(t.rows) for t in tables) > MAX_ROWS:
        raise InvalidImportFile(f"at most {MAX_ROWS} rows per import: split the file")
    for table in tables:
        table.rows = [r for r in table.rows if any(r.values())]
    return tables


# --- parsing values ----------------------------------------------------------------------------------------
def _decimal(text: str) -> Decimal:
    cleaned = re.sub(r"[\s\u00a0\u202f]", "", text)
    cleaned = re.sub(r"[A-Za-z€$]+$", "", cleaned)
    if "," in cleaned and "." in cleaned:  # 1.234,50 or 1,234.50: the last separator is the decimal one
        last = max(cleaned.rfind(","), cleaned.rfind("."))
        cleaned = cleaned[:last].replace(",", "").replace(".", "") + "." + cleaned[last + 1 :]
    else:
        cleaned = cleaned.replace(",", ".")
    try:
        return Decimal(cleaned)
    except InvalidOperation as e:
        raise DomainError(f"'{text}' is not a number", code="INVALID_NUMBER") from e


def _bool(text: str, default: bool = True) -> bool:
    if not text:
        return default
    value = fold(text)
    if value in {"oui", "o", "yes", "y", "true", "1", "actif", "active", "x"}:
        return True
    if value in {"non", "n", "no", "false", "0", "inactif", "inactive"}:
        return False
    raise DomainError(f"'{text}': answer oui or non", code="INVALID_BOOLEAN")


_UNITS = {
    "piece": Unit.PIECE,
    "pieces": Unit.PIECE,
    "pc": Unit.PIECE,
    "unite": Unit.PIECE,
    "kg": Unit.KG,
    "kilo": Unit.KG,
    "l": Unit.LITRE,
    "litre": Unit.LITRE,
    "m": Unit.METRE,
    "metre": Unit.METRE,
    "pack": Unit.PACK,
    "lot": Unit.PACK,
}


def _unit(text: str) -> Unit:
    found = _UNITS.get(fold(text))
    if found is None:
        raise DomainError(f"unknown unit '{text}' (piece, kg, l, m or pack)", code="INVALID_UNIT")
    return found


def _attributes(row: dict[str, str]) -> dict[str, str]:
    found = {k: row[k] for k in ("taille", "couleur") if row.get(k)}
    for pair in (row.get("autres_attributs") or "").split(";"):
        if pair.strip():
            key, sep, value = pair.partition("=")
            if not sep or not key.strip() or not value.strip():
                raise DomainError(f"attribute '{pair}': write name=value", code="INVALID_ATTRIBUTE")
            found[key.strip()] = value.strip()
    return found


# --- the plan ----------------------------------------------------------------------------------------------
@dataclass
class RowResult:
    kind: str
    line: int
    name: str
    action: str
    message: str = ""


@dataclass
class Plan:
    results: list[RowResult] = field(default_factory=list)
    mappings: dict[str, dict[str, str]] = field(default_factory=dict)  # kind -> header -> field
    unmapped: dict[str, list[str]] = field(default_factory=dict)  # kind -> headers nobody recognised
    opening_stock: int = 0  # variants whose stock and/or purchase cost go to inventory
    new_categories: list[Category] = field(default_factory=list)
    new_providers: list[Provider] = field(default_factory=list)
    changed_providers: list[Provider] = field(default_factory=list)
    new_products: list[Product] = field(default_factory=list)
    changed_products: list[Product] = field(default_factory=list)

    @property
    def errors(self) -> int:
        return sum(1 for r in self.results if r.action == ERROR)

    def count(self, kind: str, action: str) -> int:
        return sum(1 for r in self.results if r.kind == kind and r.action == action)

    @property
    def ok(self) -> bool:
        return self.errors == 0 and any(r.action in (CREATE, UPDATE) for r in self.results)

    def add(self, kind: str, line: int, name: str, action: str, message: str = "") -> None:
        self.results.append(RowResult(kind, line, name, action, message))


def _cells(table: Table, mapping: dict[str, str] | None) -> list[tuple[int, dict[str, str]]]:
    use = mapping if mapping is not None else automap(table.kind, table.headers)
    cells = []
    for offset, raw in enumerate(table.rows):
        cells.append((table.first_line + offset, {use[h]: v for h, v in raw.items() if h in use and v}))
    return cells


@dataclass(frozen=True)
class _Context:
    uow: Any
    shop_id: UUID
    currency: Currency
    categories: dict[str, Category]  # by folded name
    providers: dict[str, Provider]  # by folded name
    plan: Plan


def _plan_categories(ctx: _Context, cells: list[tuple[int, dict[str, str]]]) -> None:
    for line, row in cells:
        name = row.get("categorie", "")
        try:
            if not name:
                raise DomainError("category name is empty", code="NAME_REQUIRED")
            parent = None
            if row.get("categorie_parente"):
                parent = ctx.categories.get(fold(row["categorie_parente"]))
                if parent is None:
                    raise DomainError(
                        f"parent category '{row['categorie_parente']}' not found", code="NOT_FOUND"
                    )
            existing = ctx.categories.get(fold(name))
            if existing is not None:
                ctx.plan.add("categories", line, name, SKIP, "already exists")
                continue
            category = Category.create(shop_id=ctx.shop_id, name=name, parent=parent)
        except DomainError as e:
            ctx.plan.add("categories", line, name, ERROR, str(e))
            continue
        ctx.categories[fold(name)] = category
        ctx.plan.new_categories.append(category)
        ctx.plan.add("categories", line, name, CREATE)


def _provider_details(row: dict[str, str]) -> dict[str, Any]:
    details: dict[str, Any] = {}
    for column, attribute in (
        ("contact", "contact_name"),
        ("telephone", "phone"),
        ("email", "email"),
        ("adresse", "address"),
        ("conditions_paiement", "payment_terms"),
        ("notes", "notes"),
    ):
        if row.get(column):
            details[attribute] = row[column]
    if row.get("delai_livraison_jours"):
        details["lead_time_days"] = int(_decimal(row["delai_livraison_jours"]))
    if row.get("actif"):
        details["active"] = _bool(row["actif"])
    return details


def _plan_providers(ctx: _Context, cells: list[tuple[int, dict[str, str]]]) -> None:
    for line, row in cells:
        name = row.get("nom", "")
        try:
            if not name:
                raise DomainError("provider name is empty", code="NAME_REQUIRED")
            details = _provider_details(row)
            existing = ctx.providers.get(fold(name))
            if existing is None:
                provider = Provider.create(shop_id=ctx.shop_id, name=name, **details)
                ctx.providers[fold(name)] = provider
                ctx.plan.new_providers.append(provider)
                ctx.plan.add("providers", line, name, CREATE)
            elif existing in ctx.plan.new_providers:
                ctx.plan.add("providers", line, name, SKIP, "listed twice in the file")
            elif details:
                existing.update(**details)
                if existing not in ctx.plan.changed_providers:
                    ctx.plan.changed_providers.append(existing)
                ctx.plan.add("providers", line, name, UPDATE)
            else:
                ctx.plan.add("providers", line, name, SKIP, "already exists")
        except (DomainError, ValueError) as e:
            ctx.plan.add("providers", line, name, ERROR, str(e))


def _find_product(ctx: _Context, rows: list[tuple[int, dict[str, str]]]) -> Product | None:
    name = rows[0][1]["produit"]
    found: dict[UUID, Product] = {}
    for _, row in rows:
        for code in (row.get("reference"), row.get("code_barres"), row.get("qr_code")):
            if code and (p := ctx.uow.products.by_code(code)) is not None:
                found[p.id] = p
    if not found:
        for p in ctx.uow.products.search(q=name, category_id=None, active=None, after=None, limit=50):
            if fold(p.name) == fold(name):
                found[p.id] = p
    if len(found) > 1:
        raise DomainError(
            "the references of these rows belong to several existing products: "
            + ", ".join(sorted(p.name for p in found.values())),
            code="AMBIGUOUS_MATCH",
        )
    return next(iter(found.values()), None)


def _spec(ctx: _Context, row: dict[str, str], current: Any = None) -> VariantSpec:
    currency = Currency(row["devise"].upper()) if row.get("devise") else ctx.currency
    prices: list[Money] = list(current.prices.values()) if current else []
    if row.get("prix_vente"):
        price = Money.of(_decimal(row["prix_vente"]), currency)
        prices = [p for p in prices if p.currency is not currency] + [price]
    elif not current:
        raise DomainError("sale price is empty", code="PRICE_REQUIRED")
    attributes = _attributes(row) or (dict(current.attributes) if current else {})
    return VariantSpec(
        prices=prices,
        sku=row.get("reference") or (current.sku.value if current else None),
        barcode=row.get("code_barres") or (current.barcode.value if current and current.barcode else None),
        qr_code=row.get("qr_code") or (current.qr_code.value if current and current.qr_code else None),
        attributes=attributes,
        min_stock=int(_decimal(row["stock_min"]))
        if row.get("stock_min")
        else (current.min_stock if current else 0),
        active=_bool(row["actif"]) if row.get("actif") else (current.active if current else True),
    )


def _details(ctx: _Context, row: dict[str, str]) -> dict[str, Any]:
    """Product-level fields the first row of the product sets (only those that are filled in)."""
    details: dict[str, Any] = {}
    if row.get("marque"):
        details["brand"] = row["marque"]
    if row.get("description"):
        details["description"] = row["description"]
    if row.get("unite"):
        details["unit"] = _unit(row["unite"])
    if row.get("tva"):
        details["tax_rate"] = _decimal(row["tva"])
    if row.get("categorie"):
        category = ctx.categories.get(fold(row["categorie"]))
        if category is None:  # a category named only in the product file is created
            category = Category.create(shop_id=ctx.shop_id, name=row["categorie"])
            ctx.categories[fold(row["categorie"])] = category
            ctx.plan.new_categories.append(category)
        details["category_id"] = category.id
    if row.get("fournisseur"):
        provider = ctx.providers.get(fold(row["fournisseur"]))
        if provider is None:
            raise DomainError(
                f"provider '{row['fournisseur']}' does not exist: add it to the providers first",
                code="PROVIDER_NOT_FOUND",
            )
        details["provider_id"] = provider.id
    return details


def _match_variant(product: Product, row: dict[str, str]) -> Any:
    sku = (row.get("reference") or "").strip().upper()
    for variant in product.variants:
        if sku and variant.sku.value == sku:
            return variant
        if row.get("code_barres") and variant.barcode and variant.barcode.value == row["code_barres"]:
            return variant
    if not sku and not row.get("code_barres"):
        wanted = _attributes(row)
        for variant in product.variants:
            if variant.attributes == wanted:
                return variant
    return None


def _opening(ctx: _Context, row: dict[str, str], variant: Any) -> dict[str, Any] | None:
    """The stock on hand and purchase cost this row declares for its variant, if any."""
    if not row.get("stock_initial") and not row.get("prix_achat"):
        return None
    quantity = None
    if row.get("stock_initial"):
        number = _decimal(row["stock_initial"])
        if number < 0 or number != number.to_integral_value():
            raise DomainError("initial stock must be a whole number, zero or more", code="INVALID_STOCK")
        quantity = int(number)
    cost = None
    if row.get("prix_achat"):
        currency = Currency(row["devise"].upper()) if row.get("devise") else ctx.currency
        cost = Money.of(_decimal(row["prix_achat"]), currency)
        if cost.is_negative():
            raise DomainError("purchase price cannot be negative", code="NEGATIVE_COST")
    if not quantity and cost is None:
        return None
    return {
        "variant_id": str(variant.id),
        "quantity": quantity,
        "unit_cost": cost.as_dict() if cost else None,
    }


def _plan_products(ctx: _Context, cells: list[tuple[int, dict[str, str]]], used_skus: set[str]) -> None:
    matched: set[UUID] = set()
    groups: dict[str, list[tuple[int, dict[str, str]]]] = {}
    for line, row in cells:
        if not row.get("produit"):
            ctx.plan.add("products", line, "", ERROR, "product name is empty")
            continue
        groups.setdefault(fold(row["produit"]), []).append((line, row))
    for rows in groups.values():
        name = rows[0][1]["produit"]
        lines = [line for line, _ in rows]
        try:
            existing = _find_product(ctx, rows)
            details = _details(ctx, rows[0][1])
            base = ctx.currency
            variants_of_rows: list[Any] = []
            if existing is None:
                specs = [_spec(ctx, row) for _, row in rows]
                product = Product.create(
                    shop_id=ctx.shop_id, name=name, variants=specs, base_currency=base, **details
                )
                variants_of_rows = list(product.variants)
                action = CREATE
            else:
                if existing.id in matched:
                    raise DomainError(
                        f"'{existing.name}' is already matched by another product of the file",
                        code="DUPLICATE_PRODUCT",
                    )
                matched.add(existing.id)
                product = existing
                if details:
                    product.update(base_currency=base, **details)
                for _, row in rows:
                    variant = _match_variant(product, row)
                    if variant is None:
                        variants_of_rows.append(product.add_variant(_spec(ctx, row), base))
                    else:
                        variants_of_rows.append(
                            product.update_variant(variant.id, _spec(ctx, row, variant), base)
                        )
                product.pull_events()  # one announcement carrying the final state, not one per edit
                product.republish()
                action = UPDATE
            skus = product.skus()
            duplicated = skus & used_skus
            if duplicated:
                raise DomainError(
                    f"references listed in several products of the file: {sorted(duplicated)}",
                    code="DUPLICATE_SKU",
                )
            taken = ctx.uow.products.taken_skus(skus, exclude_product=product.id)
            if taken:
                raise DomainError(
                    f"references already used by another product: {sorted(taken)}", code="DUPLICATE_SKU"
                )
            used_skus |= skus
            openings = [
                o
                for (_, row), variant in zip(rows, variants_of_rows, strict=True)
                if (o := _opening(ctx, row, variant))
            ]
            if openings:
                product.record(
                    ProductOpeningStock(
                        shop_id=ctx.shop_id,
                        aggregate_id=product.id,
                        aggregate_version=product.version + 1,
                        lines=openings,
                    )
                )
                ctx.plan.opening_stock += len(openings)
        except (DomainError, ValueError) as e:
            for line in lines:
                ctx.plan.add("products", line, name, ERROR, str(e))
            continue
        (ctx.plan.new_products if action == CREATE else ctx.plan.changed_products).append(product)
        for line in lines:
            ctx.plan.add("products", line, name, action)


def build_plan(
    uow: Any,
    shop_id: UUID,
    tables: list[Table],
    mappings: dict[str, dict[str, str]] | None = None,
) -> Plan:
    settings = uow.shop_settings.get(shop_id)
    plan = Plan()
    ctx = _Context(
        uow=uow,
        shop_id=shop_id,
        currency=settings.currency if settings else Currency.XOF,
        categories={fold(c.name): c for c in uow.categories.all()},
        providers={fold(p.name): p for p in uow.providers.search(q=None, after=None, limit=10_000)},
        plan=plan,
    )
    by_kind = {t.kind: t for t in tables}
    for kind in ("categories", "providers", "products"):  # later kinds may refer to earlier ones
        table = by_kind.get(kind)
        if table is None:
            continue
        mapping = (mappings or {}).get(kind)
        use = mapping if mapping is not None else automap(kind, table.headers)
        plan.mappings[kind] = use
        plan.unmapped[kind] = [h for h in table.headers if h not in use]
        if REQUIRED[kind] not in use.values():
            raise InvalidImportFile(f"no column for '{REQUIRED[kind]}' in the {kind} file: map one")
        cells = _cells(table, use)
        if kind == "categories":
            _plan_categories(ctx, cells)
        elif kind == "providers":
            _plan_providers(ctx, cells)
        else:
            _plan_products(ctx, cells, set())
    return plan


# --- use case ----------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class ImportCatalog:
    uow: UowFactory
    cache: ProductCache | None = None

    def __call__(
        self,
        actor: Actor,
        *,
        tables: list[Table],
        mappings: dict[str, dict[str, str]] | None = None,
        apply: bool,
    ) -> tuple[Plan, bool]:
        """The plan, and whether it was applied (only a plan with no error is, and only when asked)."""
        actor.require(Permission.CATALOG_WRITE)
        if any(t.kind == "providers" for t in tables):
            actor.require(Permission.PROVIDERS_WRITE)
        with self.uow(actor.shop_id) as uow:
            plan = build_plan(uow, actor.shop_id, tables, mappings)
            if not (apply and plan.ok):
                return plan, False
            created = {p.id for p in plan.new_products}
            changed = {p.id for p in plan.changed_products if p.id not in created}
            adding = (
                sum(1 for p in plan.new_products if p.active)
                + sum(1 for p in plan.changed_products if p.id in changed and p.active)
                - uow.products.count_active(changed)
            )
            ensure_product_room(uow, actor.shop_id, adding)
            for category in plan.new_categories:
                uow.categories.add(category)
            for provider in plan.new_providers:
                uow.providers.add(provider)
            for provider in plan.changed_providers:
                if provider not in plan.new_providers:
                    uow.providers.save(provider)
            for product in plan.new_products:
                uow.products.add(product)
            for product in plan.changed_products:
                uow.products.save(product)
            uow.commit()
        if self.cache:
            for product in plan.changed_products:
                self.cache.evict(actor.shop_id, product.id)
        return plan, True


__all__ = [
    "ERROR",
    "ImportCatalog",
    "InvalidImportFile",
    "Plan",
    "Table",
    "automap",
    "read_tables",
]
