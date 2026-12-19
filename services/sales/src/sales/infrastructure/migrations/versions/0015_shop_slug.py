"""sales: the shop's subdomain, projected from account.shop.*.v1 (so a subdomain opens the catalogue)

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-19
"""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("shop_profiles", sa.Column("slug", sa.String(40)))
    op.create_index("ix_shop_profiles_slug", "shop_profiles", ["slug"])


def downgrade() -> None:
    op.drop_index("ix_shop_profiles_slug", table_name="shop_profiles")
    op.drop_column("shop_profiles", "slug")
