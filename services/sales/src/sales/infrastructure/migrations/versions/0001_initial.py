"""sales: shop profiles, product refs, availability, customers, orders, payments, sales, counters, RLS

Revision ID: 0001
Revises:
Create Date: 2026-12-06
"""

import sqlalchemy as sa
from alembic import op
from gnango_db.migrations import create_messaging_tables, enable_rls, timestamps

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TABLES = (
    "shop_profiles",
    "product_refs",
    "variant_refs",
    "availability",
    "customers",
    "orders",
    "payments",
    "sales",
    "counters",
)


def _at(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "shop_profiles",
        sa.Column("shop_id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("currency", sa.String(3)),
        sa.Column("country", sa.String(2)),
        sa.Column("market", sa.String(20)),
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
        sa.Column("version", sa.Integer(), nullable=False),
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
        "availability",
        sa.Column("variant_id", sa.Uuid(), primary_key=True),
        sa.Column("location_id", sa.Uuid(), primary_key=True),
        sa.Column("shop_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("available", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        *timestamps(),
    )
    op.create_table(
        "customers",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("shop_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("email", sa.String(200)),
        sa.Column("socials", sa.JSON(), nullable=False),
        sa.Column("notes", sa.Text()),
        _at("created_at", nullable=False),
        sa.Column("orders_count", sa.Integer(), nullable=False),
        sa.Column("total_spent_amount", sa.BigInteger()),
        sa.Column("total_spent_currency", sa.String(3)),
        _at("first_purchase_at"),
        _at("last_purchase_at"),
        sa.Column("version", sa.Integer(), nullable=False),
        *timestamps(),
        sa.UniqueConstraint("shop_id", "phone"),
    )
    op.create_table(
        "orders",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("shop_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("number", sa.String(20), nullable=False),
        sa.Column("token", sa.String(64), nullable=False, unique=True),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, index=True),
        sa.Column("customer_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("buyer", sa.JSON(), nullable=False),
        sa.Column("lines", sa.JSON(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("total_amount", sa.BigInteger(), nullable=False),
        _at("created_at", nullable=False),
        _at("expires_at"),
        sa.Column("campaign_id", sa.Uuid()),
        sa.Column("created_by", sa.Uuid()),
        sa.Column("note", sa.String(500)),
        _at("paid_at"),
        sa.Column("closed_reason", sa.String(200)),
        sa.Column("shortages", sa.JSON(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        *timestamps(),
        sa.UniqueConstraint("shop_id", "number"),
    )
    op.create_index(
        "ix_orders_open_deadline",
        "orders",
        ["expires_at"],
        postgresql_where=sa.text("status IN ('placed', 'awaiting_payment')"),
    )
    op.create_table(
        "payments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("shop_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("order_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("method", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, index=True),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        _at("created_at", nullable=False),
        sa.Column("provider_ref", sa.String(100)),
        sa.Column("checkout_url", sa.String(500)),
        _at("confirmed_at"),
        sa.Column("failure_reason", sa.String(200)),
        sa.Column("version", sa.Integer(), nullable=False),
        *timestamps(),
    )
    op.create_table(
        "sales",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("shop_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("order_id", sa.Uuid(), nullable=False, unique=True),
        sa.Column("order_number", sa.String(20), nullable=False),
        sa.Column("receipt_number", sa.String(20), nullable=False),
        sa.Column("token", sa.String(64), nullable=False, unique=True),
        sa.Column("channel", sa.String(20), nullable=False, index=True),
        sa.Column("customer_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("buyer", sa.JSON(), nullable=False),
        sa.Column("lines", sa.JSON(), nullable=False),
        sa.Column("total_amount", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("payment_method", sa.String(20), nullable=False),
        _at("paid_at", nullable=False),
        sa.Column("campaign_id", sa.Uuid()),
        sa.Column("sold_by", sa.Uuid()),
        sa.Column("version", sa.Integer(), nullable=False),
        *timestamps(),
        sa.UniqueConstraint("shop_id", "receipt_number"),
    )
    op.create_table(
        "counters",
        sa.Column("shop_id", sa.Uuid(), primary_key=True),
        sa.Column("key", sa.String(40), primary_key=True),
        sa.Column("value", sa.Integer(), nullable=False),
        *timestamps(),
    )
    create_messaging_tables()
    for table in TABLES:
        enable_rls(table)


def downgrade() -> None:
    for table in ("inbox", "outbox", *reversed(TABLES)):
        op.drop_table(table)
