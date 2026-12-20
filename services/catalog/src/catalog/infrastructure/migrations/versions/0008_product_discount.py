"""catalog: a sale (percentage, name, dates) on a product

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-20
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("products", sa.Column("discount", sa.JSON()))


def downgrade() -> None:
    op.drop_column("products", "discount")
