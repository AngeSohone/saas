"""sales: the shop's payout identifiers (Stripe connected account, SPI beneficiary) and the payment QR payload

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-12
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("shop_profiles", sa.Column("stripe_account_id", sa.String(64)))
    op.add_column("shop_profiles", sa.Column("spi_merchant_id", sa.String(120)))
    op.add_column("payments", sa.Column("qr_payload", sa.String(1000)))


def downgrade() -> None:
    op.drop_column("payments", "qr_payload")
    op.drop_column("shop_profiles", "spi_merchant_id")
    op.drop_column("shop_profiles", "stripe_account_id")
