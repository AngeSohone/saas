"""marketing: shop profiles, product refs, variant refs, campaigns, outbox/inbox, RLS

Revision ID: 0001
Revises:
Create Date: 2026-12-05
"""

import sqlalchemy as sa
from alembic import op
from gnango_db.migrations import create_messaging_tables, enable_rls, timestamps

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TABLES = ("shop_profiles", "product_refs", "variant_refs", "campaigns")


def upgrade() -> None:
    op.create_table(
        "shop_profiles",
        sa.Column("shop_id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("currency", sa.String(3)),
        sa.Column("features", sa.JSON(), nullable=False),
        sa.Column("facebook_catalog_id", sa.String(64)),
        sa.Column("whatsapp_catalog_id", sa.String(64)),
        sa.Column("tiktok_shop_id", sa.String(64)),
        sa.Column("version", sa.Integer(), nullable=False),
        *timestamps(),
    )
    op.create_table(
        "product_refs",
        sa.Column("product_id", sa.Uuid(), primary_key=True),
        sa.Column("shop_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("brand", sa.String(120)),
        sa.Column("images", sa.JSON(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("variants", sa.JSON(), nullable=False),
        *timestamps(),
    )
    op.create_table(
        "variant_refs",
        sa.Column("variant_id", sa.Uuid(), primary_key=True),
        sa.Column("shop_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("product_id", sa.Uuid(), nullable=False, index=True),
        *timestamps(),
    )
    op.create_table(
        "campaigns",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("shop_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("supply_id", sa.Uuid(), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("items", sa.JSON(), nullable=False),
        sa.Column("publications", sa.JSON(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        *timestamps(),
    )
    create_messaging_tables()
    for table in TABLES:
        enable_rls(table)


def downgrade() -> None:
    for table in ("inbox", "outbox", *reversed(TABLES)):
        op.drop_table(table)
