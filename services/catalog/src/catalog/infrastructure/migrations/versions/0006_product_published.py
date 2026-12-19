"""catalog: a product is shown in the public catalogue only when published

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-19
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # existing products stay visible: they were all on the catalogue
    op.add_column("products", sa.Column("published", sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade() -> None:
    op.drop_column("products", "published")
