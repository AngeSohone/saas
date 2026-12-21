"""Composition root for the marketing API."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from gnango_db.base import make_engine
from gnango_kernel.clock import SystemClock
from gnango_web.app import build_cache, build_token_verifier, create_app
from gnango_web.telemetry import instrument_sqlalchemy
from sqlalchemy import text

from marketing.domain.model import Channel
from marketing.infrastructure.pages import MetaPageClient, SandboxPageClient
from marketing.infrastructure.publishers import MetaCatalogPublisher, SandboxPublisher
from marketing.infrastructure.secrets import FernetSecretBox
from marketing.infrastructure.signing import FernetSealer, HmacSigner
from marketing.infrastructure.social_login import (
    MetaLogin,
    MetaPagesLogin,
    SandboxSocialLogin,
    TikTokShopLogin,
)
from marketing.infrastructure.sql import sql_uow_factory
from marketing.infrastructure.tiktok import TikTokPublisher
from marketing.interfaces.api.routes_v1 import router
from marketing.settings import MarketingSettings


def build_publishers(settings: MarketingSettings) -> dict[Channel, Any]:
    """Sandbox in dev; otherwise Meta (Facebook, WhatsApp) and TikTok Shop, each with the shop's own token."""
    if settings.social_sandbox:
        sandbox = SandboxPublisher()
        return dict.fromkeys(Channel, sandbox)
    box = FernetSecretBox(settings.encryption_keys)
    meta = MetaCatalogPublisher(box, settings.meta_graph_version)
    tiktok = (
        TikTokPublisher(
            settings.tiktok_app_key,
            settings.tiktok_app_secret.get_secret_value(),
            box,
            weight_grams=settings.tiktok_default_weight_grams,
            size_cm=(
                settings.tiktok_default_length_cm,
                settings.tiktok_default_width_cm,
                settings.tiktok_default_height_cm,
            ),
        )
        if settings.tiktok_app_key
        and settings.tiktok_app_secret
        and settings.tiktok_app_secret.get_secret_value()
        else None
    )
    return {Channel.FACEBOOK: meta, Channel.WHATSAPP: meta, Channel.TIKTOK: tiktok}


def build_social_logins(settings: MarketingSettings) -> dict[str, Any]:
    """Sandbox in dev; otherwise the real network when Gnango's app for it is configured."""
    if settings.social_sandbox:
        return {p: SandboxSocialLogin(p, settings.web_app_url) for p in ("meta", "tiktok", "meta_pages")}
    meta = (
        MetaLogin(
            settings.meta_app_id,
            settings.meta_app_secret.get_secret_value(),
            settings.meta_graph_version,
            settings.meta_business_id,
        )
        if settings.meta_app_id and settings.meta_app_secret
        else None
    )
    pages = (
        MetaPagesLogin(
            settings.meta_app_id, settings.meta_app_secret.get_secret_value(), settings.meta_graph_version
        )
        if settings.meta_app_id and settings.meta_app_secret
        else None
    )
    tiktok = (
        TikTokShopLogin(
            settings.tiktok_app_key, settings.tiktok_app_secret.get_secret_value(), settings.tiktok_service_id
        )
        if settings.tiktok_app_key and settings.tiktok_app_secret and settings.tiktok_service_id
        else None
    )
    return {"meta": meta, "tiktok": tiktok, "meta_pages": pages}


def build_page_client(settings: MarketingSettings) -> Any:
    return SandboxPageClient() if settings.social_sandbox else MetaPageClient(settings.meta_graph_version)


def build_app(
    settings: MarketingSettings | None = None,
    *,
    uow_factory: Any = None,
    token_verifier: Any = None,
    cache: Any = None,
    clock: Any = None,
    publishers: dict[Channel, Any] | None = None,
    social_logins: dict[str, Any] | None = None,
    page_client: Any = None,
) -> FastAPI:
    settings = settings or MarketingSettings()
    clock = clock or SystemClock()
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
        routers=[router],
        token_verifier=token_verifier or build_token_verifier(settings),
        cache=cache or build_cache(settings),
        readiness=readiness,
        state={
            "uow_factory": uow_factory,
            "clock": clock,
            "signer": HmacSigner(settings.social_state_key.get_secret_value(), clock),
            "sealer": FernetSealer(settings.social_state_key.get_secret_value()),
            "social_logins": social_logins if social_logins is not None else build_social_logins(settings),
            "publishers": publishers if publishers is not None else build_publishers(settings),
            "page_client": page_client or build_page_client(settings),
            "secrets": FernetSecretBox(settings.encryption_keys),
            "settings": settings,
        },
    )
