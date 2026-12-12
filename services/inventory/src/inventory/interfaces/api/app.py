"""Composition root for the inventory API."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from gnango_db.base import make_engine
from gnango_web.app import build_cache, build_token_verifier, create_app
from gnango_web.telemetry import instrument_sqlalchemy
from sqlalchemy import text

from inventory.infrastructure.sql import sql_uow_factory
from inventory.interfaces.api.routes_ops import router as operations_router
from inventory.interfaces.api.routes_v1 import router
from inventory.settings import InventorySettings


def build_app(
    settings: InventorySettings | None = None,
    *,
    uow_factory: Any = None,
    token_verifier: Any = None,
    cache: Any = None,
    clock: Any = None,
) -> FastAPI:
    settings = settings or InventorySettings()
    readiness = []
    if uow_factory is None:
        engine = make_engine(settings.database_url)
        instrument_sqlalchemy(engine)
        uow_factory = sql_uow_factory(engine)

        def database() -> None:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))

        readiness.append(database)
    return create_app(
        settings=settings,
        routers=[operations_router, router],  # first: /stock/valuation before /stock/{variant_id}
        token_verifier=token_verifier or build_token_verifier(settings),
        cache=cache or build_cache(settings),
        readiness=readiness,
        state={"uow_factory": uow_factory, "clock": clock},
    )
