"""sales: orders remember that inventory let their held units go (inventory.reservation.expired.v1)

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-29
"""

import sqlalchemy as sa
from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # a payment arriving after the hold ended must find the units still free: the stock never goes below zero
    op.add_column("orders", sa.Column("hold_ended_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("orders", "hold_ended_at")
