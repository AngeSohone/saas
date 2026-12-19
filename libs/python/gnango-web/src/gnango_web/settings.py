from __future__ import annotations

from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ServiceSettings(BaseSettings):
    """Settings common to every service. Each key is documented in the service's .env.example."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    service_name: str
    service_version: str = "0.1.0"
    environment: str = "dev"

    # PostgreSQL only (psycopg 3). Default: the service's local database from compose.yaml.
    database_url: str = ""
    # how events travel between services: RabbitMQ (default) or PostgreSQL (no broker to run)
    broker: Literal["rabbitmq", "postgres"] = "rabbitmq"
    rabbitmq_url: str = "amqp://guest:guest@localhost:5672/"
    # BROKER=postgres: one database shared by every service, only for the broker tables
    events_database_url: str | None = None
    redis_url: str | None = None

    jwt_issuer: str = "http://localhost:8080/realms/gnango"
    jwt_audience: str = "gnango-api"
    jwks_url: str | None = None
    jwt_public_key_pem: str | None = None  # local dev without Keycloak only

    otel_exporter_otlp_endpoint: str | None = None
    otel_traces_sample_ratio: float = 1.0
    log_level: str = "INFO"
    cors_origins: list[str] = []

    @model_validator(mode="after")
    def _postgres(self) -> ServiceSettings:
        if not self.database_url:
            name = self.service_name
            self.database_url = f"postgresql+psycopg://{name}:{name}@localhost:5432/{name}"
        if not self.database_url.startswith(("postgresql+psycopg://", "postgresql://")):
            raise ValueError("DATABASE_URL must be a PostgreSQL URL (postgresql+psycopg://...)")
        return self

    @model_validator(mode="after")
    def _broker(self) -> ServiceSettings:
        if self.broker == "postgres" and not (self.events_database_url or "").startswith(
            ("postgresql+psycopg://", "postgresql://")
        ):
            raise ValueError("BROKER=postgres needs EVENTS_DATABASE_URL (postgresql+psycopg://...)")
        return self

    @property
    def resolved_jwks_url(self) -> str:
        return self.jwks_url or f"{self.jwt_issuer.rstrip('/')}/protocol/openid-connect/certs"
