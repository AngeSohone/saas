"""FastAPI application factory shared by all services."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable, Sequence
from contextlib import AbstractAsyncContextManager
from typing import Any

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from gnango_web.auth import JwtTokenVerifier, dev_key_provider, jwks_key_provider, static_key_provider
from gnango_web.cache import Cache, InMemoryCache, RedisCache
from gnango_web.problems import current_trace_id, install_problem_handlers
from gnango_web.settings import ServiceSettings
from gnango_web.telemetry import instrument_fastapi, instrument_redis, setup_telemetry
from gnango_web.versioning import Deprecation, install_versioning

ReadinessCheck = Callable[[], None]


def build_token_verifier(settings: ServiceSettings) -> JwtTokenVerifier:
    provider = jwks_key_provider(settings.resolved_jwks_url)
    if settings.jwt_public_key_pem:
        if settings.environment != "dev":
            raise ValueError("JWT_PUBLIC_KEY_PEM (dev tokens) is only allowed with ENVIRONMENT=dev")
        from cryptography.hazmat.primitives.serialization import load_pem_public_key

        dev_key = static_key_provider(load_pem_public_key(settings.jwt_public_key_pem.encode()))
        # with an explicit JWKS_URL (Keycloak running), accept both; otherwise dev tokens only
        provider = dev_key_provider(provider, dev_key) if settings.jwks_url else dev_key
    return JwtTokenVerifier(settings.jwt_issuer, settings.jwt_audience, provider)


def build_cache(settings: ServiceSettings) -> Cache:
    if settings.redis_url:
        instrument_redis()
        return RedisCache(settings.redis_url, namespace=settings.service_name)
    return InMemoryCache()


def create_app(
    *,
    settings: ServiceSettings,
    routers: Sequence[APIRouter],
    token_verifier: Any,
    cache: Cache,
    readiness: Sequence[ReadinessCheck] = (),
    deprecations: list[Deprecation] | None = None,
    lifespan: Callable[[FastAPI], AbstractAsyncContextManager[None]] | None = None,
    state: dict[str, Any] | None = None,
) -> FastAPI:
    setup_telemetry(
        settings.service_name,
        settings.service_version,
        settings.environment,
        settings.otel_exporter_otlp_endpoint,
        settings.log_level,
        settings.otel_traces_sample_ratio,
    )
    app = FastAPI(
        title=f"Gnango {settings.service_name} API",
        version=settings.service_version,
        lifespan=lifespan,
        openapi_url="/openapi.json",
        docs_url="/docs",
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.token_verifier = token_verifier
    app.state.cache = cache
    for key, value in (state or {}).items():
        setattr(app.state, key, value)

    install_problem_handlers(app)
    install_versioning(app, deprecations)

    @app.middleware("http")
    async def _request_ids(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        if (trace_id := current_trace_id()) is not None:
            response.headers["X-Trace-Id"] = trace_id
        return response

    if settings.cors_origins or settings.cors_origin_regex:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_origin_regex=settings.cors_origin_regex,
            allow_methods=["*"],
            allow_headers=["*"],
            expose_headers=["ETag", "Location", "X-Request-Id", "X-Trace-Id", "Deprecation", "Sunset"],
        )

    @app.get("/health", include_in_schema=False)
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready", include_in_schema=False)
    def ready() -> JSONResponse:
        failures = []
        for check in readiness:
            try:
                check()
            except Exception as exc:
                failures.append(f"{getattr(check, '__name__', 'check')}: {exc}")
        if failures:
            return JSONResponse({"status": "unavailable", "failures": failures}, status_code=503)
        return JSONResponse({"status": "ready"})

    for router in routers:
        app.include_router(router)
    instrument_fastapi(app)
    return app
