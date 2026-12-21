"""marketing: a shop's whole-catalogue campaign (one per shop), next to supply and product campaigns

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-21
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("campaigns", sa.Column("catalog", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.drop_constraint("campaigns_one_source", "campaigns", type_="check")
    op.create_check_constraint(
        "campaigns_one_source",
        "campaigns",
        "(CASE WHEN catalog THEN 1 ELSE 0 END) + (CASE WHEN supply_id IS NULL THEN 0 ELSE 1 END)"
        " + (CASE WHEN product_id IS NULL THEN 0 ELSE 1 END) = 1",
    )
    op.create_index(
        "campaigns_one_catalog_per_shop",
        "campaigns",
        ["shop_id"],
        unique=True,
        postgresql_where=sa.text("catalog"),
    )


def downgrade() -> None:
    op.execute("DELETE FROM campaigns WHERE catalog")
    op.drop_index("campaigns_one_catalog_per_shop", table_name="campaigns")
    op.drop_constraint("campaigns_one_source", "campaigns", type_="check")
    op.create_check_constraint(
        "campaigns_one_source", "campaigns", "(supply_id IS NULL) <> (product_id IS NULL)"
    )
    op.drop_column("campaigns", "catalog")
