"""sales: the shop's charges (rent, salaries, transport…) for the monthly analysis

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-20
"""

import sqlalchemy as sa
from alembic import op
from gnango_db.migrations import enable_rls, timestamps

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "expenses",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("shop_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("spent_on", sa.Date(), nullable=False, index=True),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column("label", sa.String(120), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("created_by", sa.Uuid()),
        *timestamps(),
    )
    enable_rls("expenses")


def downgrade() -> None:
    op.drop_table("expenses")
