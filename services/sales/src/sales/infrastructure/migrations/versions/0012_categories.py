"""sales: the shop's categories (from catalog.category.upserted.v1) and each product's category

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-13
"""

import sqlalchemy as sa
from alembic import op
from gnango_db.migrations import enable_rls, timestamps

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "category_refs",
        sa.Column("category_id", sa.Uuid(), primary_key=True),
        sa.Column("shop_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("parent_id", sa.Uuid()),
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
        *timestamps(),
    )
    enable_rls("category_refs")
    op.add_column("product_refs", sa.Column("category_id", sa.Uuid()))
    op.create_index("ix_product_refs_category_id", "product_refs", ["category_id"])


def downgrade() -> None:
    op.drop_index("ix_product_refs_category_id", "product_refs")
    op.drop_column("product_refs", "category_id")
    op.drop_table("category_refs")
