"""inventory: provider on stock movements (provenance of received goods)

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-04
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("stock_movements", sa.Column("provider_id", sa.Uuid()))
    # backfill receptions recorded before this column existed, from their supply
    op.execute(
        "UPDATE stock_movements m SET provider_id = s.provider_id FROM supplies s "
        "WHERE m.reason = 'supply' AND m.reference = 'supply:' || s.id::text"
    )
    op.create_index(
        "ix_stock_movements_provenance",
        "stock_movements",
        ["variant_id", "provider_id"],
        postgresql_where=sa.text("reason = 'supply'"),
    )


def downgrade() -> None:
    op.drop_index("ix_stock_movements_provenance", "stock_movements")
    op.drop_column("stock_movements", "provider_id")
