"""sales: the product's clip, projected from catalog.product.updated.v1

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-19
"""

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("product_refs", sa.Column("video", sa.String(512)))


def downgrade() -> None:
    op.drop_column("product_refs", "video")
