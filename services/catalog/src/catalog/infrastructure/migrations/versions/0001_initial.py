"""catalog: shop settings, categories, providers, products, variants, outbox/inbox, RLS

Revision ID: 0001
Revises:
Create Date: 2026-12-04
"""

import sqlalchemy as sa
from alembic import op
from gnango_db.migrations import create_messaging_tables, enable_rls, timestamps

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "shop_settings",
        sa.Column("shop_id", sa.Uuid(), primary_key=True),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("tax_rate", sa.Numeric(5, 2), nullable=False),
        *timestamps(),
    )
    op.create_table(
        "categories",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("shop_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("parent_id", sa.Uuid(), sa.ForeignKey("categories.id")),
        sa.Column("version", sa.Integer(), nullable=False),
        *timestamps(),
    )
    op.create_table(
        "providers",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("shop_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("contact_name", sa.String(120)),
        sa.Column("phone", sa.String(32)),
        sa.Column("email", sa.String(254)),
        sa.Column("address", sa.String(300)),
        sa.Column("payment_terms", sa.String(120)),
        sa.Column("lead_time_days", sa.Integer(), nullable=False),
        sa.Column("notes", sa.Text()),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        *timestamps(),
    )
    op.create_table(
        "products",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("shop_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("category_id", sa.Uuid(), sa.ForeignKey("categories.id"), index=True),
        sa.Column("brand", sa.String(80)),
        sa.Column("description", sa.Text()),
        sa.Column("unit", sa.String(10), nullable=False),
        sa.Column("tax_rate", sa.Numeric(5, 2)),
        sa.Column("images", sa.JSON(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        *timestamps(),
    )
    op.create_table(
        "variants",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("shop_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("product_id", sa.Uuid(), sa.ForeignKey("products.id"), nullable=False, index=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("sku", sa.String(64), nullable=False),
        sa.Column("barcode", sa.String(128), index=True),
        sa.Column("attributes", sa.JSON(), nullable=False),
        sa.Column("prices", sa.JSON(), nullable=False),
        sa.Column("min_stock", sa.Integer(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("cost_amount", sa.BigInteger()),
        sa.Column("cost_currency", sa.String(3)),
        *timestamps(),
        sa.UniqueConstraint("shop_id", "sku", name="uq_variants_shop_sku"),
    )
    create_messaging_tables()
    for table in ("shop_settings", "categories", "providers", "products", "variants"):
        enable_rls(table)


def downgrade() -> None:
    for table in ("inbox", "outbox", "variants", "products", "providers", "categories", "shop_settings"):
        op.drop_table(table)
