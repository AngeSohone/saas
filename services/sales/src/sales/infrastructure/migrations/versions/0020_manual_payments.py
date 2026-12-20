"""sales: how the owner is paid directly (PayPal, bank account), from account.shop.*.v1

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-20
"""

import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "shop_profiles", sa.Column("manual_payments", sa.JSON(), nullable=False, server_default="{}")
    )


def downgrade() -> None:
    op.drop_column("shop_profiles", "manual_payments")
