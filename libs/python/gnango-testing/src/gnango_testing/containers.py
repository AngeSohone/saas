"""Testcontainers on Podman (rootless). Used by tests marked `integration`."""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager

POSTGRES_IMAGE = "docker.io/library/postgres:16-alpine"
RABBITMQ_IMAGE = "docker.io/library/rabbitmq:4-management-alpine"


def configure_podman() -> None:
    """Point testcontainers at the Podman socket and disable Ryuk (needs privileges)."""
    os.environ.setdefault("TESTCONTAINERS_RYUK_DISABLED", "true")
    if "DOCKER_HOST" in os.environ or shutil.which("podman") is None:
        return
    try:
        path = subprocess.run(
            ["podman", "machine", "inspect", "--format", "{{.ConnectionInfo.PodmanSocket.Path}}"],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
            timeout=20,
        ).stdout.strip()
    except (subprocess.SubprocessError, OSError):
        path = f"{os.environ.get('XDG_RUNTIME_DIR', '/run/user/1000')}/podman/podman.sock"
    if path:
        os.environ["DOCKER_HOST"] = f"unix://{path}"


@contextmanager
def postgres_url() -> Iterator[str]:
    configure_podman()
    from testcontainers.postgres import PostgresContainer

    with PostgresContainer(
        POSTGRES_IMAGE, username="app", password="app", dbname="app", driver="psycopg"
    ) as pg:
        yield pg.get_connection_url()


@contextmanager
def rabbitmq_url() -> Iterator[str]:
    configure_podman()
    from testcontainers.rabbitmq import RabbitMqContainer

    with RabbitMqContainer(RABBITMQ_IMAGE) as rabbit:
        host = rabbit.get_container_host_ip()
        port = rabbit.get_exposed_port(rabbit.port)
        yield f"amqp://guest:guest@{host}:{port}/"


def service_database(server_url: str, name: str) -> str:
    """Create a fresh database owned by a NON-superuser role (superusers bypass RLS); return its URL."""
    import secrets

    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    admin = create_engine(server_url, isolation_level="AUTOCOMMIT")
    suffix = secrets.token_hex(3)
    role, database, password = f"{name}_{suffix}", f"{name}_{suffix}", secrets.token_hex(8)
    with admin.connect() as conn:
        conn.execute(text(f"CREATE ROLE {role} LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD '{password}'"))
        conn.execute(text(f"CREATE DATABASE {database} OWNER {role}"))
    admin.dispose()
    url = make_url(server_url).set(username=role, password=password, database=database)
    return url.render_as_string(hide_password=False)
