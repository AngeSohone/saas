"""`gnango-catalog api | worker | migrate | republish-products`"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import uvicorn

from catalog.settings import CatalogSettings

MIGRATIONS = Path(__file__).resolve().parent.parent / "infrastructure" / "migrations"


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else "api"
    settings = CatalogSettings()
    if command == "api":
        from catalog.interfaces.api.app import build_app

        uvicorn.run(build_app(settings), host="0.0.0.0", port=8000, proxy_headers=True)  # noqa: S104
    elif command == "worker":
        from gnango_db.base import make_engine
        from gnango_web.app import build_cache
        from gnango_web.runtime import run_worker

        from catalog.infrastructure.cache import KeyValueProductCache
        from catalog.infrastructure.sql import sql_uow_factory
        from catalog.interfaces.worker import handlers

        engine = make_engine(settings.database_url)
        cache = KeyValueProductCache(build_cache(settings), settings.product_cache_ttl_seconds)
        asyncio.run(run_worker(settings, engine, handlers(sql_uow_factory(engine), cache)))
    elif command == "migrate":
        from gnango_db.migrations import upgrade_head

        upgrade_head(MIGRATIONS, settings.database_url)
    elif command == "republish-products":
        # rebuild consumers' projections (e.g. inventory categories after its migration 0003)
        from gnango_db.base import make_engine
        from gnango_web.app import build_cache

        from catalog.application.use_cases import RepublishProducts
        from catalog.infrastructure.cache import KeyValueProductCache
        from catalog.infrastructure.sql import shops_with_products, sql_uow_factory

        engine = make_engine(settings.database_url)
        cache = KeyValueProductCache(build_cache(settings), settings.product_cache_ttl_seconds)
        republish = RepublishProducts(sql_uow_factory(engine), cache=cache)
        for shop_id in shops_with_products(engine):
            print(f"{shop_id}: {republish(shop_id)} product(s) republished")
    else:
        sys.exit(f"unknown command {command!r}; use api | worker | migrate | republish-products")
