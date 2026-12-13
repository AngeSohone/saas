"""sales: the courier's phone and amount (set before the link), and when the shop paid them

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-13
"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("courier_phone", sa.String(20)))
    op.add_column("orders", sa.Column("courier_fee", sa.Integer()))
    op.add_column("orders", sa.Column("courier_settled_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("orders", "courier_settled_at")
    op.drop_column("orders", "courier_fee")
    op.drop_column("orders", "courier_phone")
