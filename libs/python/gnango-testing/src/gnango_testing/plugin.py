"""pytest plugin (auto-loaded): shared fixtures for every service's tests."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from gnango_testing.containers import postgres_url, rabbitmq_url
from gnango_testing.tokens import TokenFactory


@pytest.fixture(scope="session")
def tokens() -> TokenFactory:
    return TokenFactory()


@pytest.fixture(scope="session")
def pg_server_url() -> Iterator[str]:
    with postgres_url() as url:
        yield url


@pytest.fixture(scope="session")
def rabbit_url() -> Iterator[str]:
    with rabbitmq_url() as url:
        yield url
