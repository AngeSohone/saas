"""catalog: the product type of a category (clothing, shoes…): it sets the variant options of a product

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-19
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("categories", sa.Column("product_type", sa.String(20)))


def downgrade() -> None:
    op.drop_column("categories", "product_type")
