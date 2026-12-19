"""Shop subdomains: the first free address derived from a name."""

from __future__ import annotations

from account.application.ports import UowFactory
from account.domain.slug import SLUG_MAX, InvalidSlug, check_slug, slugify


def unique_slug(uow: UowFactory, name: str) -> str:
    """`awa-wax`, then `awa-wax-2`, `awa-wax-3`... Shops are tenant-scoped, so the lookup runs as the system
    (the address is unique across all of them); the unique index settles two shops asking at once."""
    base = slugify(name)
    with uow(system=True) as everyone:
        for n in range(1, 200):
            suffix = "" if n == 1 else f"-{n}"
            candidate = base[: SLUG_MAX - len(suffix)].rstrip("-") + suffix
            try:
                check_slug(candidate)
            except InvalidSlug:
                continue  # reserved or too short: the next number may do
            if not everyone.shops.slug_taken(candidate):
                return candidate
    raise InvalidSlug("no free address could be derived from this name: choose one")
