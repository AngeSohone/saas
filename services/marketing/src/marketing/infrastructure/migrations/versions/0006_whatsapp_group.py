"""marketing: the shop's WhatsApp group invite link (where the owner tests posts)

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-12
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("shop_profiles", sa.Column("whatsapp_group_link", sa.String(300)))


def downgrade() -> None:
    op.drop_column("shop_profiles", "whatsapp_group_link")
