"""account: how the owner is paid directly (PayPal, bank account)

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-20
"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("shops", sa.Column("manual_payments", sa.JSON(), nullable=False, server_default="{}"))


def downgrade() -> None:
    op.drop_column("shops", "manual_payments")
