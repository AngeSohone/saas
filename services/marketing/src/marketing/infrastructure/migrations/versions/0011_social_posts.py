"""marketing: the owner's own Facebook Page / Instagram account, and their posts

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-21
"""

import sqlalchemy as sa
from alembic import op
from gnango_db.migrations import enable_rls, timestamps

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for column, size in (("page_id", 64), ("page_name", 200), ("instagram_id", 64), ("instagram_name", 200)):
        op.add_column("shop_profiles", sa.Column(column, sa.String(size)))
    op.add_column("shop_profiles", sa.Column("page_token_sealed", sa.String(1000)))
    op.create_table(
        "social_posts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("shop_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("images", sa.JSON(), nullable=False),
        sa.Column("link", sa.String(1000)),
        sa.Column("product_id", sa.Uuid()),
        sa.Column("networks", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False, index=True),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), index=True),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("created_by", sa.Uuid()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("results", sa.JSON(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        *timestamps(),
    )
    enable_rls("social_posts")


def downgrade() -> None:
    op.drop_table("social_posts")
    for column in ("page_token_sealed", "instagram_name", "instagram_id", "page_name", "page_id"):
        op.drop_column("shop_profiles", column)
