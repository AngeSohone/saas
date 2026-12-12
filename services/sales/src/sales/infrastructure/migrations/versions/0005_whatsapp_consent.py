"""sales: the customer's WhatsApp marketing consent (opt-in, with when and how)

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
    # existing customers were never asked: unknown, so no marketing message goes to them
    op.add_column(
        "customers", sa.Column("whatsapp_consent", sa.String(12), nullable=False, server_default="unknown")
    )
    op.add_column("customers", sa.Column("whatsapp_consent_at", sa.DateTime(timezone=True)))
    op.add_column("customers", sa.Column("whatsapp_consent_source", sa.String(12)))


def downgrade() -> None:
    op.drop_column("customers", "whatsapp_consent_source")
    op.drop_column("customers", "whatsapp_consent_at")
    op.drop_column("customers", "whatsapp_consent")
