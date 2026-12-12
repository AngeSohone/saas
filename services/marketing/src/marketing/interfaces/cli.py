"""`gnango-marketing api | worker | migrate`"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import uvicorn

from marketing.settings import MarketingSettings

MIGRATIONS = Path(__file__).resolve().parent.parent / "infrastructure" / "migrations"


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else "api"
    settings = MarketingSettings()
    if command == "api":
        from marketing.interfaces.api.app import build_app

        uvicorn.run(build_app(settings), host="0.0.0.0", port=8000, proxy_headers=True)  # noqa: S104
    elif command == "worker":
        from gnango_db.base import make_engine
        from gnango_web.runtime import run_worker

        from marketing.infrastructure.sql import sql_uow_factory
        from marketing.interfaces.worker import handlers

        engine = make_engine(settings.database_url)
        asyncio.run(run_worker(settings, engine, handlers(sql_uow_factory(engine))))
    elif command == "migrate":
        from gnango_db.migrations import upgrade_head

        upgrade_head(MIGRATIONS, settings.database_url)
    else:
        sys.exit(f"unknown command {command!r}; use api | worker | migrate")
