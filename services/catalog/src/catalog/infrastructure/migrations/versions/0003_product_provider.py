"""catalog: main provider of a product

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-04
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("products", sa.Column("provider_id", sa.Uuid(), sa.ForeignKey("providers.id")))
    op.create_index("ix_products_provider_id", "products", ["provider_id"])


def downgrade() -> None:
    op.drop_index("ix_products_provider_id", "products")
    op.drop_column("products", "provider_id")
