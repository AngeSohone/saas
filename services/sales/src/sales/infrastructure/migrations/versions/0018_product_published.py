"""sales: only published products are listed in the public catalogue

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-19
"""

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # existing products stay listed: they were all on the catalogue
    op.add_column(
        "product_refs", sa.Column("published", sa.Boolean(), nullable=False, server_default=sa.true())
    )


def downgrade() -> None:
    op.drop_column("product_refs", "published")
