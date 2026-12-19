"""sales: the shop's logo, projected from account.shop.*.v1

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-20
"""

import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("shop_profiles", sa.Column("logo", sa.String(512)))


def downgrade() -> None:
    op.drop_column("shop_profiles", "logo")
