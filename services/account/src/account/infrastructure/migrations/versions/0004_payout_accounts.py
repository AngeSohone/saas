"""account: payout accounts entered by owners, pending a platform admin's check

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-04
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for column in ("spi_pending", "stripe_pending"):
        flag: sa.Column[bool] = sa.Column(column, sa.Boolean(), nullable=False, server_default="false")
        op.add_column("subscriptions", flag)
    op.add_column("subscriptions", sa.Column("payout_submitted_at", sa.DateTime(timezone=True)))
    op.add_column("subscriptions", sa.Column("payout_submitted_by", sa.Uuid()))


def downgrade() -> None:
    for column in ("payout_submitted_by", "payout_submitted_at", "stripe_pending", "spi_pending"):
        op.drop_column("subscriptions", column)
