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
        from gnango_kernel.clock import SystemClock
        from gnango_web.runtime import run_worker

        from marketing.application.social_login import RenewMetaTokens, RenewTikTokTokens
        from marketing.application.social_posts import PublishDuePosts
        from marketing.infrastructure.secrets import FernetSecretBox
        from marketing.infrastructure.sql import sql_uow_factory
        from marketing.interfaces.api.app import build_page_client, build_social_logins
        from marketing.interfaces.worker import handlers

        engine = make_engine(settings.database_url)
        uow = sql_uow_factory(engine)
        box, logins, clock = (
            FernetSecretBox(settings.encryption_keys),
            build_social_logins(settings),
            SystemClock(),
        )
        renew = RenewMetaTokens(uow, box, logins, clock)
        renew_tiktok = RenewTikTokTokens(uow, box, logins, clock)
        publish_due = PublishDuePosts(uow, clock, box, build_page_client(settings))
        asyncio.run(
            run_worker(
                settings,
                engine,
                handlers(uow),
                periodic=[(6 * 3600.0, renew), (6 * 3600.0, renew_tiktok), (60.0, publish_due)],
            )
        )
    elif command == "migrate":
        from gnango_db.migrations import upgrade_head

        upgrade_head(MIGRATIONS, settings.database_url)
    else:
        sys.exit(f"unknown command {command!r}; use api | worker | migrate")
