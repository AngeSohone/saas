"""Write each service's OpenAPI document to contracts/openapi/<service>.json (`make openapi`).

The TypeScript client used by web and mobile (packages/api-client) is generated from these files, and CI
diffs them against main to catch breaking changes (docs/architecture/api.md).
"""

from __future__ import annotations

import json
from pathlib import Path

from gnango_testing.tokens import TokenFactory
from gnango_web.cache import InMemoryCache

OUT = Path(__file__).resolve().parent.parent / "contracts" / "openapi"


def main() -> None:
    from account.infrastructure.memory import InMemoryAccountUow
    from account.interfaces.api.app import build_app as account_app
    from catalog.infrastructure.memory import InMemoryCatalogUow
    from catalog.interfaces.api.app import build_app as catalog_app
    from inventory.infrastructure.memory import InMemoryInventoryUow
    from inventory.interfaces.api.app import build_app as inventory_app
    from marketing.infrastructure.memory import InMemoryMarketingUow
    from marketing.interfaces.api.app import build_app as marketing_app
    from sales.infrastructure.memory import InMemorySalesUow
    from sales.interfaces.api.app import build_app as sales_app

    verifier = TokenFactory().verifier()
    OUT.mkdir(parents=True, exist_ok=True)
    for name, build, uow in (
        ("account", account_app, InMemoryAccountUow),
        ("catalog", catalog_app, InMemoryCatalogUow),
        ("inventory", inventory_app, InMemoryInventoryUow),
        ("marketing", marketing_app, InMemoryMarketingUow),
        ("sales", sales_app, InMemorySalesUow),
    ):
        spec = build(uow_factory=uow(), token_verifier=verifier, cache=InMemoryCache()).openapi()
        (OUT / f"{name}.json").write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n")
        print(f"{name}: {len(spec['paths'])} paths")


if __name__ == "__main__":
    main()
