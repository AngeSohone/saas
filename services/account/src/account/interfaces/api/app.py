"""Composition root for the account API."""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from gnango_db.base import make_engine
from gnango_kernel.clock import Clock, SystemClock
from gnango_web.app import build_cache, build_token_verifier, create_app
from gnango_web.telemetry import instrument_sqlalchemy
from sqlalchemy import text
from starlette.middleware.base import BaseHTTPMiddleware

from account.application.integrations import LoadCredentials
from account.application.plans import REFRESH_SECONDS, LoadPlanSettings
from account.domain.integrations import Provider
from account.infrastructure.identity import KeycloakProvisioner, NoProvisioner
from account.infrastructure.mailer import NoMailer, SmtpInvitationMailer
from account.infrastructure.payments import NoGateway, SandboxGateway
from account.infrastructure.paypal_connect import PayPalConnect
from account.infrastructure.secrets import FernetSecretBox
from account.infrastructure.sql import sql_uow_factory
from account.infrastructure.stripe_connect import StripeConnect
from account.interfaces.api.admin_v1 import router as admin_router
from account.interfaces.api.routes_v1 import router
from account.settings import AccountSettings

log = logging.getLogger(__name__)


def build_stripe_connect(uow_factory: Any, secret_box: Any, settings: AccountSettings) -> Any:
    """Creates the shops' Stripe accounts with the key an admin set in the Stripe integration."""
    box = secret_box or FernetSecretBox(settings.encryption_keys)
    load = LoadCredentials(uow_factory, box)

    def secret_key() -> str | None:
        credentials = load(Provider.STRIPE)
        return credentials.get("secret_key") if credentials else None

    return StripeConnect(secret_key)


def build_paypal_connect(settings: AccountSettings) -> Any:
    def secret(value: Any) -> Any:
        return lambda: value.get_secret_value() if value and value.get_secret_value() else None

    return PayPalConnect(
        lambda: settings.paypal_client_id or None,
        secret(settings.paypal_client_secret),
        lambda: settings.paypal_partner_id or None,
        api_url=settings.paypal_api_url,
    )


def build_mailer(settings: AccountSettings) -> Any:
    if not settings.smtp_host:
        return NoMailer()
    return SmtpInvitationMailer(
        host=settings.smtp_host,
        port=settings.smtp_port,
        username=settings.smtp_username,
        password=settings.smtp_password.get_secret_value() if settings.smtp_password else None,
        sender=settings.smtp_sender,
        security=settings.smtp_security,
    )


def build_provisioner(settings: AccountSettings) -> Any:
    if not (settings.keycloak_url and settings.keycloak_admin_client_secret):
        return NoProvisioner()
    return KeycloakProvisioner(
        base_url=settings.keycloak_url,
        realm=settings.keycloak_realm,
        client_id=settings.keycloak_admin_client_id,
        client_secret=settings.keycloak_admin_client_secret.get_secret_value(),
    )


def build_app(
    settings: AccountSettings | None = None,
    *,
    uow_factory: Any = None,
    token_verifier: Any = None,
    cache: Any = None,
    clock: Clock | None = None,
    secret_box: Any = None,
    payment_gateway: Any = None,
    mailer: Any = None,
    provisioner: Any = None,
    stripe_connect: Any = None,
    paypal_connect: Any = None,
) -> FastAPI:
    settings = settings or AccountSettings()
    readiness = []
    if uow_factory is None:
        engine = make_engine(settings.database_url)
        instrument_sqlalchemy(engine)
        uow_factory = sql_uow_factory(engine)

        def database() -> None:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))

        readiness.append(database)
    app = create_app(
        settings=settings,
        routers=[router, admin_router],
        token_verifier=token_verifier or build_token_verifier(settings),
        cache=cache or build_cache(settings),
        readiness=readiness,
        state={
            "uow_factory": uow_factory,
            "clock": clock or SystemClock(),
            "secret_box": secret_box or FernetSecretBox(settings.encryption_keys),
            "mailer": mailer or build_mailer(settings),
            "stripe_connect": stripe_connect or build_stripe_connect(uow_factory, secret_box, settings),
            "paypal_connect": paypal_connect or build_paypal_connect(settings),
            "provisioner": provisioner or build_provisioner(settings),
            "payment_gateway": payment_gateway
            or (SandboxGateway(settings.web_app_url) if settings.payments_sandbox else NoGateway()),
        },
    )
    _keep_plans_fresh(app, uow_factory)
    return app


def _keep_plans_fresh(app: FastAPI, uow_factory: Any) -> None:
    """Apply what an admin edited on the plans (features, limits, prices): when the app starts, then every
    `REFRESH_SECONDS` on a request, so every process follows an edit made in another."""
    load = LoadPlanSettings(uow_factory)
    state = {"at": 0.0}

    async def refresh(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        if time.monotonic() - state["at"] > REFRESH_SECONDS:
            state["at"] = time.monotonic()
            try:
                await run_in_threadpool(load)
            except Exception:
                log.warning("plan settings not loaded", exc_info=True)
        return await call_next(request)

    app.add_middleware(BaseHTTPMiddleware, dispatch=refresh)
