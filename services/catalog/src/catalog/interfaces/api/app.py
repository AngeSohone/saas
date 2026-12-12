"""Composition root for the catalog API."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from gnango_db.base import make_engine
from gnango_web.app import build_cache, build_token_verifier, create_app
from gnango_web.telemetry import instrument_sqlalchemy
from sqlalchemy import text

from catalog.infrastructure.cache import KeyValueProductCache
from catalog.infrastructure.media import LocalMediaStore, normalize_photo
from catalog.infrastructure.sql import sql_uow_factory
from catalog.interfaces.api.routes_v1 import media_router, router
from catalog.settings import CatalogSettings


def build_app(
    settings: CatalogSettings | None = None,
    *,
    uow_factory: Any = None,
    token_verifier: Any = None,
    cache: Any = None,
    media_store: Any = None,
) -> FastAPI:
    settings = settings or CatalogSettings()
    readiness = []
    if uow_factory is None:
        engine = make_engine(settings.database_url)
        instrument_sqlalchemy(engine)
        uow_factory = sql_uow_factory(engine)

        def database() -> None:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))

        readiness.append(database)
    cache = cache or build_cache(settings)
    return create_app(
        settings=settings,
        routers=[router, media_router],
        token_verifier=token_verifier or build_token_verifier(settings),
        cache=cache,
        readiness=readiness,
        state={
            "uow_factory": uow_factory,
            "product_cache": KeyValueProductCache(cache, settings.product_cache_ttl_seconds),
            "media_store": media_store or LocalMediaStore(settings.media_dir, settings.media_public_url),
            "normalize_photo": normalize_photo,
        },
    )
