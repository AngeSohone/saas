"""account: the shop's subdomain (`<slug>.example.com`), unique, backfilled from the shop names

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-19
"""

import re
import unicodedata

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

# kept in step with account.domain.slug (a migration must not import application code that may change)
RESERVED = set(
    [
        "www",
        "app",
        "api",
        "auth",
        "admin",
        "mail",
        "email",
        "smtp",
        "imap",
        "pop",
        "ftp",
        "ns1",
        "ns2",
        "mx",
        "webmail",
        "static",
        "assets",
        "cdn",
        "media",
        "status",
        "help",
        "support",
        "docs",
        "blog",
        "shop",
        "shops",
        "store",
        "staging",
        "dev",
        "test",
        "demo",
        "login",
        "logout",
        "signup",
        "register",
        "account",
        "accounts",
        "dashboard",
        "gnango",
        "root",
        "localhost",
        "autoconfig",
        "autodiscover",
        "_dmarc",
    ]
)


def _slugify(name: str) -> str:
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]+", "-", folded).strip("-")[:40].strip("-")
    return base if len(base) >= 3 else (base + "-boutique").strip("-")[:40]


def upgrade() -> None:
    op.add_column("shops", sa.Column("slug", sa.String(40)))
    op.execute("SELECT set_config('app.bypass_rls', 'on', true)")  # every shop, whatever its tenant
    bind = op.get_bind()
    taken: set[str] = set()
    for shop_id, name in bind.execute(sa.text("SELECT id, name FROM shops ORDER BY dt_created, id")).all():
        base, n = _slugify(name), 1
        while True:
            suffix = "" if n == 1 else f"-{n}"
            candidate = base[: 40 - len(suffix)].rstrip("-") + suffix
            if candidate not in taken and candidate not in RESERVED:
                break
            n += 1
        taken.add(candidate)
        bind.execute(sa.text("UPDATE shops SET slug = :s WHERE id = :i"), {"s": candidate, "i": shop_id})
    op.alter_column("shops", "slug", nullable=False)
    op.create_unique_constraint("uq_shops_slug", "shops", ["slug"])


def downgrade() -> None:
    op.drop_constraint("uq_shops_slug", "shops", type_="unique")
    op.drop_column("shops", "slug")
