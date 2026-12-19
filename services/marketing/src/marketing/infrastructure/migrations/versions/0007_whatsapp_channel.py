"""marketing: the shop's WhatsApp Channel and its pages on other networks (set by a Gnango admin)

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-19
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("shop_profiles", sa.Column("whatsapp_channel_id", sa.String(100)))
    op.add_column("shop_profiles", sa.Column("social_profiles", sa.JSON()))


def downgrade() -> None:
    op.drop_column("shop_profiles", "social_profiles")
    op.drop_column("shop_profiles", "whatsapp_channel_id")
