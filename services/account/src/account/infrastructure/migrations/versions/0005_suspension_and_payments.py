"""account: shop suspension and subscription payments

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-04
"""

import sqlalchemy as sa
from alembic import op
from gnango_db.migrations import enable_rls, timestamps

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("subscriptions", sa.Column("suspension_reason", sa.String(20)))
    op.add_column("subscriptions", sa.Column("suspension_note", sa.String(500)))
    op.add_column("subscriptions", sa.Column("suspended_at", sa.DateTime(timezone=True)))
    op.add_column("subscriptions", sa.Column("suspended_by", sa.Uuid()))
    op.create_table(
        "subscription_payments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("shop_id", sa.Uuid(), sa.ForeignKey("shops.id"), nullable=False, index=True),
        sa.Column("plan", sa.String(20), nullable=False),
        sa.Column("months", sa.Integer(), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("method", sa.String(20), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("reference", sa.String(120)),
        sa.Column("provider_ref", sa.String(120), index=True),
        sa.Column("checkout_url", sa.String(500)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("paid_at", sa.DateTime(timezone=True)),
        sa.Column("version", sa.Integer(), nullable=False),
        *timestamps(),
    )
    enable_rls("subscription_payments")


def downgrade() -> None:
    op.drop_table("subscription_payments")
    for column in ("suspended_by", "suspended_at", "suspension_note", "suspension_reason"):
        op.drop_column("subscriptions", column)
