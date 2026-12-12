"""inventory: product category on variant refs and stock items (stock by category)

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-05
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("variant_refs", sa.Column("category_id", sa.Uuid()))
    op.add_column("stock_items", sa.Column("category_id", sa.Uuid()))
    op.create_index("ix_stock_items_category_id", "stock_items", ["category_id"])
    # filled by the next catalog.product.* event of each product (`catalog republish-products` for all)


def downgrade() -> None:
    op.drop_index("ix_stock_items_category_id", "stock_items")
    op.drop_column("stock_items", "category_id")
    op.drop_column("variant_refs", "category_id")
