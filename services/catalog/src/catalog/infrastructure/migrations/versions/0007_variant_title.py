"""catalog: a variant may have a title, shown to the customer when ordering

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-20
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("variants", sa.Column("title", sa.String(80)))


def downgrade() -> None:
    op.drop_column("variants", "title")
