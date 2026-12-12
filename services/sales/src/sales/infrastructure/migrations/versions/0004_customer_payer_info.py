"""sales: what a payment tells us about the payer (country, city) and one customer per email

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-12
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("customers", sa.Column("country", sa.String(2)))
    op.add_column("customers", sa.Column("city", sa.String(120)))
    # emails were free text: lower-case them, and keep the first customer's email where two collide
    op.execute("UPDATE customers SET email = lower(trim(email)) WHERE email IS NOT NULL")
    op.execute(
        "UPDATE customers SET email = NULL WHERE email IS NOT NULL AND id NOT IN ("
        "SELECT DISTINCT ON (shop_id, email) id FROM customers WHERE email IS NOT NULL "
        "ORDER BY shop_id, email, created_at, id)"
    )
    op.create_index(
        "uq_customers_shop_email",
        "customers",
        ["shop_id", "email"],
        unique=True,
        postgresql_where=sa.text("email IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_customers_shop_email", table_name="customers")
    op.drop_column("customers", "city")
    op.drop_column("customers", "country")
