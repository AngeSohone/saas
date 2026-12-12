"""account: platform integrations (payment and social-network API credentials, secrets encrypted)

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-04
"""

import sqlalchemy as sa
from alembic import op
from gnango_db.migrations import timestamps

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # platform-level: no shop_id, so no row-level security (only admins reach it, through the API)
    op.create_table(
        "platform_integrations",
        sa.Column("provider", sa.String(40), primary_key=True),
        sa.Column("environment", sa.String(20), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.Column("secrets", sa.JSON(), nullable=False),
        sa.Column("updated_by", sa.Uuid()),
        sa.Column("version", sa.Integer(), nullable=False),
        *timestamps(),
    )


def downgrade() -> None:
    op.drop_table("platform_integrations")
