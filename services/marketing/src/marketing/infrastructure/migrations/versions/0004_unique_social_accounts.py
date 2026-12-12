"""marketing: a catalogue or TikTok shop is linked to one Gnango shop only (owners link their own now)

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-12
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

COLUMNS = ("facebook_catalog_id", "whatsapp_catalog_id", "tiktok_shop_id")


def upgrade() -> None:
    # unique indexes are not filtered by row-level security: they hold across every shop
    for column in COLUMNS:
        op.create_index(
            f"uq_shop_profiles_{column}",
            "shop_profiles",
            [column],
            unique=True,
            postgresql_where=f"{column} IS NOT NULL",
        )


def downgrade() -> None:
    for column in COLUMNS:
        op.drop_index(f"uq_shop_profiles_{column}", table_name="shop_profiles")
