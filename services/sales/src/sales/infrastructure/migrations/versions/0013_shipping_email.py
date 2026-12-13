"""sales: the customer's language and the shipment (carrier, tracking code) of an order

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-13
"""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("language", sa.String(5), nullable=False, server_default="fr"))
    op.add_column("orders", sa.Column("carrier", sa.String(60)))
    op.add_column("orders", sa.Column("tracking_code", sa.String(80)))
    op.add_column("orders", sa.Column("tracking_url", sa.String(300)))
    op.add_column("orders", sa.Column("shipped_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    for column in ("shipped_at", "tracking_url", "tracking_code", "carrier", "language"):
        op.drop_column("orders", column)
