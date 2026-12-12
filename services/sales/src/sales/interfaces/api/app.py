"""Composition root for the sales API."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from gnango_db.base import make_engine
from gnango_kernel.clock import SystemClock
from gnango_web.app import build_cache, build_token_verifier, create_app
from gnango_web.telemetry import instrument_sqlalchemy
from sqlalchemy import text

from sales.domain.model import PaymentMethod
from sales.infrastructure.gateways import NoGateway, SandboxGateway
from sales.infrastructure.receipt_pdf import PdfReceipts
from sales.infrastructure.spi import SpiGateway
from sales.infrastructure.sql import sql_uow_factory
from sales.infrastructure.stripe import RoutingGateway, StripeGateway
from sales.interfaces.api.routes_public import router as public_router
from sales.interfaces.api.routes_v1 import router
from sales.settings import SalesSettings


def build_gateway(settings: SalesSettings) -> Any:
    """Sandbox in dev (both methods); otherwise one real gateway per method that is configured (ADR-0010)."""
    if settings.payments_sandbox:
        return SandboxGateway(settings.web_app_url)
    gateways: dict[PaymentMethod, Any] = {}
    if settings.stripe_secret_key and settings.stripe_secret_key.get_secret_value():
        gateways[PaymentMethod.CARD] = StripeGateway(
            settings.stripe_secret_key.get_secret_value(),
            settings.web_app_url,
            api_url=settings.stripe_api_url,
        )
    if (
        settings.spi_client_id
        and settings.spi_client_secret
        and settings.spi_client_secret.get_secret_value()
        and settings.spi_webhook_secret
        and settings.spi_webhook_secret.get_secret_value()
    ):
        gateways[PaymentMethod.SPI] = SpiGateway(
            api_url=settings.spi_api_url,
            token_url=settings.spi_token_url,
            client_id=settings.spi_client_id,
            client_secret=settings.spi_client_secret.get_secret_value(),
            participant_code=settings.spi_participant_code,
            ttl_seconds=settings.spi_payment_ttl_seconds,
        )
    return RoutingGateway(gateways) if gateways else NoGateway()


def build_app(
    settings: SalesSettings | None = None,
    *,
    uow_factory: Any = None,
    token_verifier: Any = None,
    cache: Any = None,
    clock: Any = None,
    gateway: Any = None,
) -> FastAPI:
    settings = settings or SalesSettings()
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
        routers=[public_router, router],
        token_verifier=token_verifier or build_token_verifier(settings),
        cache=cache or build_cache(settings),
        readiness=readiness,
        state={
            "uow_factory": uow_factory,
            "clock": clock or SystemClock(),
            "gateway": gateway if gateway is not None else build_gateway(settings),
            "receipts": PdfReceipts(),
            "settings": settings,
        },
    )
