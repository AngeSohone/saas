"""The shop's subdomain: `<slug>.example.com` opens its public catalogue.

A slug is a DNS label: 3 to 40 lowercase letters, digits and single hyphens, never at either end. Names the
platform itself uses (`www`, `api`, `auth`, ...) are reserved, and `xx--` labels are refused (punycode).
"""

from __future__ import annotations

import re
import unicodedata

from gnango_kernel.errors import DomainError

SLUG_MIN, SLUG_MAX = 3, 40
SLUG = re.compile(r"[a-z0-9](?:[a-z0-9]|-(?!-))*[a-z0-9]")

#: host names the platform uses (or may use) itself, and ones that would look official
RESERVED = frozenset(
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


class InvalidSlug(DomainError):
    code = "INVALID_SLUG"


def slugify(name: str) -> str:
    """A candidate from a shop name: accents folded, everything else but letters and digits becomes `-`."""
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]+", "-", folded).strip("-")[:SLUG_MAX].strip("-")
    return base if len(base) >= SLUG_MIN else (base + "-boutique").strip("-")[:SLUG_MAX]


def check_slug(value: str) -> str:
    """The slug cleaned (trimmed, lowercased), or `InvalidSlug`."""
    slug = value.strip().lower()
    if not SLUG_MIN <= len(slug) <= SLUG_MAX or not SLUG.fullmatch(slug):
        raise InvalidSlug(
            f"the address must have {SLUG_MIN} to {SLUG_MAX} letters, digits or single hyphens, "
            "and not start or end with a hyphen"
        )
    if slug in RESERVED:
        raise InvalidSlug("this address is reserved")
    return slug
