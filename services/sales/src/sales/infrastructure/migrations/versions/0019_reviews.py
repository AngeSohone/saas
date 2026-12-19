"""sales: customers' reviews of the products they bought, and the review invitation sent by email

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-19
"""

import sqlalchemy as sa
from alembic import op
from gnango_db.migrations import enable_rls, timestamps

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "reviews",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("shop_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("product_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("order_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("author", sa.String(60), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("comment", sa.String(1000)),
        sa.Column("hidden", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("order_id", "product_id"),
        *timestamps(),
    )
    enable_rls("reviews")
    # orders paid before this release are not invited: only the next ones are
    op.add_column("orders", sa.Column("review_invited_at", sa.DateTime(timezone=True)))
    op.execute("UPDATE orders SET review_invited_at = now() WHERE status = 'paid'")


def downgrade() -> None:
    op.drop_column("orders", "review_invited_at")
    op.drop_table("reviews")
