"""catalog: one short video per product

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-19
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("products", sa.Column("video", sa.String(512)))


def downgrade() -> None:
    op.drop_column("products", "video")
