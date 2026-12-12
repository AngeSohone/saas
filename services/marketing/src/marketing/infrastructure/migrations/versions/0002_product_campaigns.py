"""marketing: a campaign is a reception's (supply_id) or a single product's (product_id)

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-06
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("campaigns", "supply_id", nullable=True)
    op.add_column("campaigns", sa.Column("product_id", sa.Uuid(), nullable=True))
    op.create_unique_constraint("campaigns_product_id_key", "campaigns", ["product_id"])
    op.create_check_constraint(
        "campaigns_one_source", "campaigns", "(supply_id IS NULL) <> (product_id IS NULL)"
    )


def downgrade() -> None:
    op.execute("DELETE FROM campaigns WHERE supply_id IS NULL")
    op.drop_constraint("campaigns_one_source", "campaigns", type_="check")
    op.drop_constraint("campaigns_product_id_key", "campaigns", type_="unique")
    op.drop_column("campaigns", "product_id")
    op.alter_column("campaigns", "supply_id", nullable=False)
