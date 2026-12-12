"""account: the shop's delivery fee and the order amount from which delivery is free

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-12
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("shops", sa.Column("delivery_fee", sa.BigInteger(), nullable=False, server_default="0"))
    op.add_column("shops", sa.Column("free_delivery_from", sa.BigInteger()))


def downgrade() -> None:
    op.drop_column("shops", "free_delivery_from")
    op.drop_column("shops", "delivery_fee")
