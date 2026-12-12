"""`gnango-sales api | worker | migrate`"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import uvicorn

from sales.settings import SalesSettings

MIGRATIONS = Path(__file__).resolve().parent.parent / "infrastructure" / "migrations"


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else "api"
    settings = SalesSettings()
    if command == "api":
        from sales.interfaces.api.app import build_app

        uvicorn.run(build_app(settings), host="0.0.0.0", port=8000, proxy_headers=True)  # noqa: S104
    elif command == "worker":
        from gnango_db.base import make_engine
        from gnango_kernel.clock import SystemClock
        from gnango_web.runtime import run_worker

        from sales.application.orders import ExpireOrders
        from sales.infrastructure.sql import sql_uow_factory
        from sales.interfaces.worker import handlers

        engine = make_engine(settings.database_url)
        uow = sql_uow_factory(engine)
        expire = ExpireOrders(uow, SystemClock())  # unpaid online orders give their units back
        asyncio.run(run_worker(settings, engine, handlers(uow), periodic=[(60, expire)]))
    elif command == "migrate":
        from gnango_db.migrations import upgrade_head

        upgrade_head(MIGRATIONS, settings.database_url)
    else:
        sys.exit(f"unknown command {command!r}; use api | worker | migrate")
