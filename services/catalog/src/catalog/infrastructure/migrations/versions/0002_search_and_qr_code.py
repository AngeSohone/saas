"""catalog: PostgreSQL full-text search (products, providers) and QR code on variants

Search document: a generated, stored tsvector per row with the 'simple' configuration (catalogues mix
French, English and brand names, so no stemming), accents removed by gnango_unaccent(). Queries use prefix
terms and a pg_trgm word similarity on the name for small typos; see catalog.infrastructure.sql.text_search.
The `search` columns are not mapped in SQLModel: PostgreSQL computes them, the ORM never writes them.

unaccent and pg_trgm are trusted extensions: the database owner (non-superuser) can create them.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-04
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

# unaccent() is only STABLE (its dictionary could change); generated columns need an IMMUTABLE function.
UNACCENT = """
CREATE OR REPLACE FUNCTION gnango_unaccent(text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
AS $$ SELECT public.unaccent('public.unaccent'::regdictionary, $1) $$
"""


def _doc(*weighted: tuple[str, str]) -> str:
    return " || ".join(
        f"setweight(to_tsvector('simple'::regconfig, gnango_unaccent(coalesce({column}, ''))), '{weight}')"
        for column, weight in weighted
    )


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS unaccent WITH SCHEMA public")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA public")
    op.execute(UNACCENT)

    products = _doc(("name", "A"), ("brand", "B"), ("description", "C"))
    op.execute(f"ALTER TABLE products ADD COLUMN search tsvector GENERATED ALWAYS AS ({products}) STORED")
    op.execute("CREATE INDEX ix_products_search ON products USING gin (search)")

    providers = _doc(("name", "A"), ("contact_name", "B"), ("phone", "B"), ("email", "B"), ("notes", "C"))
    op.execute(f"ALTER TABLE providers ADD COLUMN search tsvector GENERATED ALWAYS AS ({providers}) STORED")
    op.execute("CREATE INDEX ix_providers_search ON providers USING gin (search)")

    op.add_column("variants", sa.Column("qr_code", sa.String(512)))
    op.create_index(
        "uq_variants_shop_qr_code",
        "variants",
        ["shop_id", "qr_code"],
        unique=True,
        postgresql_where=sa.text("qr_code IS NOT NULL"),
    )
    op.create_index("ix_variants_shop_barcode", "variants", ["shop_id", "barcode"])


def downgrade() -> None:
    op.drop_index("ix_variants_shop_barcode", "variants")
    op.drop_index("uq_variants_shop_qr_code", "variants")
    op.drop_column("variants", "qr_code")
    op.drop_column("providers", "search")
    op.drop_column("products", "search")
    op.execute("DROP FUNCTION IF EXISTS gnango_unaccent(text)")
