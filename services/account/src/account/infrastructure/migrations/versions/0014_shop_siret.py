"""account: the shop's SIRET

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-20
"""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("shops", sa.Column("siret", sa.String(14)))


def downgrade() -> None:
    op.drop_column("shops", "siret")
