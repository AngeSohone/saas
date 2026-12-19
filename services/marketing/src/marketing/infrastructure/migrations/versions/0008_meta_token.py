"""marketing: each shop's Meta access token, sealed (from the owner's sign-in, or set by a Gnango admin)

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-19
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("shop_profiles", sa.Column("meta_token_sealed", sa.String(1000)))
    op.add_column("shop_profiles", sa.Column("meta_token_hint", sa.String(20)))
    op.add_column("shop_profiles", sa.Column("meta_token_expires_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("shop_profiles", "meta_token_expires_at")
    op.drop_column("shop_profiles", "meta_token_hint")
    op.drop_column("shop_profiles", "meta_token_sealed")
