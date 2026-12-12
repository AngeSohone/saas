"""marketing: which linked channels the owner proved by signing in to the network

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-12
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # accounts linked before this migration were typed by an admin or an owner: none is "proved by login"
    op.add_column(
        "shop_profiles", sa.Column("login_verified", sa.JSON(), nullable=False, server_default="[]")
    )


def downgrade() -> None:
    op.drop_column("shop_profiles", "login_verified")
