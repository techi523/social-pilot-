"""Shared test fixtures.

Tests run against a real PostgreSQL when available (docker compose up);
DB-less unit tests always run.
"""

import os

import pytest


@pytest.fixture(scope="session")
def test_db_url() -> str:
    url = os.environ.get(
        "TEST_DATABASE_URL",
        "postgresql+asyncpg://socialpilot:change_me@localhost:5432/socialpilot",
    )
    return url
