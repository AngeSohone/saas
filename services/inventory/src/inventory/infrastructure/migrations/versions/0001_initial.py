"""inventory: settings, locations, variant refs, stock items, movements, supplies, outbox/inbox, RLS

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

TABLES = ("shop_settings", "locations", "variant_refs", "stock_items", "stock_movements", "supplies")


def upgrade() -> None:
    op.create_table(
        "shop_settings",
        sa.Column("shop_id", sa.Uuid(), primary_key=True),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("allow_negative_stock", sa.Boolean(), nullable=False),
        *timestamps(),
    )
    op.create_table(
        "locations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("shop_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        *timestamps(),
    )
    op.create_index(
        "uq_locations_default", "locations", ["shop_id"], unique=True, postgresql_where=sa.text("is_default")
    )
    op.create_table(
        "variant_refs",
        sa.Column("variant_id", sa.Uuid(), primary_key=True),
        sa.Column("shop_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.String(250), nullable=False),
        sa.Column("min_stock", sa.Integer(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        *timestamps(),
    )
    op.create_table(
        "stock_items",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("shop_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("variant_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("location_id", sa.Uuid(), sa.ForeignKey("locations.id"), nullable=False),
        sa.Column("label", sa.String(250), nullable=False),
        sa.Column("on_hand", sa.Integer(), nullable=False),
        sa.Column("reserved", sa.Integer(), nullable=False),
        sa.Column("avg_cost_amount", sa.BigInteger()),
        sa.Column("avg_cost_currency", sa.String(3)),
        sa.Column("min_level", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        *timestamps(),
        sa.UniqueConstraint("shop_id", "variant_id", "location_id", name="uq_stock_variant_location"),
    )
    op.create_table(
        "stock_movements",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("shop_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("variant_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("location_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(20), nullable=False),
        sa.Column("on_hand_after", sa.Integer(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("unit_cost_amount", sa.BigInteger()),
        sa.Column("unit_cost_currency", sa.String(3)),
        sa.Column("reference", sa.String(100)),
        sa.Column("note", sa.String(500)),
        sa.Column("actor_id", sa.Uuid()),
        *timestamps(),
    )
    op.create_table(
        "supplies",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("shop_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("provider_id", sa.Uuid(), index=True),
        sa.Column("reference", sa.String(80)),
        sa.Column("notes", sa.Text()),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("lines", sa.JSON(), nullable=False),
        sa.Column("fees_amount", sa.BigInteger(), nullable=False),
        sa.Column("discount_amount", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, index=True),
        sa.Column("location_id", sa.Uuid()),
        sa.Column("received_at", sa.DateTime(timezone=True)),
        sa.Column("version", sa.Integer(), nullable=False),
        *timestamps(),
    )
    create_messaging_tables()
    for table in TABLES:
        enable_rls(table)


def downgrade() -> None:
    for table in ("inbox", "outbox", *reversed(TABLES)):
        op.drop_table(table)
