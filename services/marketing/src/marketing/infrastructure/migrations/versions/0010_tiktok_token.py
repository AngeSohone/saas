"""marketing: each shop's TikTok Shop seller tokens, sealed (from the owner's sign-in)

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-21
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("shop_profiles", sa.Column("tiktok_token_sealed", sa.String(2000)))
    op.add_column("shop_profiles", sa.Column("tiktok_token_expires_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("shop_profiles", "tiktok_token_expires_at")
    op.drop_column("shop_profiles", "tiktok_token_sealed")
