"""account: the shop's logo (address of an uploaded image)

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-20
"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("shops", sa.Column("logo", sa.String(512)))


def downgrade() -> None:
    op.drop_column("shops", "logo")
