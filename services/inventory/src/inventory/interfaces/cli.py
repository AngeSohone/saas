"""`gnango-inventory api | worker | migrate | republish-stock`"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import uvicorn

from inventory.settings import InventorySettings

MIGRATIONS = Path(__file__).resolve().parent.parent / "infrastructure" / "migrations"


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else "api"
    settings = InventorySettings()
    if command == "api":
        from inventory.interfaces.api.app import build_app

        uvicorn.run(build_app(settings), host="0.0.0.0", port=8000, proxy_headers=True)  # noqa: S104
    elif command == "worker":
        from gnango_db.base import make_engine
        from gnango_kernel.clock import SystemClock
        from gnango_web.runtime import run_worker

        from inventory.application.operations import ExpireReservations
        from inventory.infrastructure.sql import sql_uow_factory
        from inventory.interfaces.worker import handlers

        engine = make_engine(settings.database_url)
        uow = sql_uow_factory(engine)
        expire = ExpireReservations(uow, SystemClock())  # unpaid orders give their units back
        asyncio.run(run_worker(settings, engine, handlers(uow), periodic=[(60, expire)]))
    elif command == "migrate":
        from gnango_db.migrations import upgrade_head

        upgrade_head(MIGRATIONS, settings.database_url)
    elif command == "republish-stock":
        # rebuild consumers' projections (sales-service availability)
        from gnango_db.base import make_engine

        from inventory.application.operations import RepublishStock
        from inventory.infrastructure.sql import shops_with_stock, sql_uow_factory

        engine = make_engine(settings.database_url)
        republish = RepublishStock(sql_uow_factory(engine))
        for shop_id in shops_with_stock(engine):
            print(f"{shop_id}: {republish(shop_id)} stock line(s) republished")
    else:
        sys.exit(f"unknown command {command!r}; use api | worker | migrate | republish-stock")
