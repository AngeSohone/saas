"""`gnango-account api | worker | migrate | republish-shops`"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import uvicorn

from account.settings import AccountSettings

MIGRATIONS = Path(__file__).resolve().parent.parent / "infrastructure" / "migrations"


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else "api"
    settings = AccountSettings()
    if command == "api":
        from account.interfaces.api.app import build_app

        uvicorn.run(build_app(settings), host="0.0.0.0", port=8000, proxy_headers=True)  # noqa: S104
    elif command == "worker":
        from gnango_db.base import make_engine
        from gnango_web.runtime import run_worker

        asyncio.run(run_worker(settings, make_engine(settings.database_url), handlers={}))
    elif command == "migrate":
        from gnango_db.migrations import upgrade_head

        upgrade_head(MIGRATIONS, settings.database_url)
    elif command == "republish-shops":
        # rebuild consumers' projections of shops and plans (e.g. a new marketing-service)
        from gnango_db.base import make_engine
        from gnango_kernel.clock import SystemClock

        from account.application.platform_shops import RepublishShops
        from account.infrastructure.sql import sql_uow_factory

        count = RepublishShops(sql_uow_factory(make_engine(settings.database_url)), SystemClock())()
        print(f"{count} shop(s) republished")
    else:
        sys.exit(f"unknown command {command!r}; use api | worker | migrate | republish-shops")
