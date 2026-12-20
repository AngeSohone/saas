"""account: the owner confirms a new payout account from an emailed link

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-20
"""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("subscriptions", sa.Column("payout_confirm_hash", sa.String(64)))
    op.add_column("subscriptions", sa.Column("payout_confirm_expires_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("subscriptions", "payout_confirm_expires_at")
    op.drop_column("subscriptions", "payout_confirm_hash")
