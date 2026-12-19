"""account: the product types a shop sells (chosen by the admin who opens it)

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-19
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("shops", sa.Column("product_types", sa.JSON(), nullable=False, server_default="[]"))


def downgrade() -> None:
    op.drop_column("shops", "product_types")
