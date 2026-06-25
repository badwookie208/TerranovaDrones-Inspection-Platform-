"""Settings validators."""
from __future__ import annotations

import pytest

from app.core.config import Settings


@pytest.mark.parametrize(
    "raw, expected",
    [
        # Already-asyncpg — pass through unchanged.
        (
            "postgresql+asyncpg://u:p@h:5432/d",
            "postgresql+asyncpg://u:p@h:5432/d",
        ),
        # Render's managed-PG connectionString shape — must get rewritten.
        (
            "postgresql://u:p@h:5432/d",
            "postgresql+asyncpg://u:p@h:5432/d",
        ),
        # Heroku-style alias — also rewritten.
        (
            "postgres://u:p@h:5432/d",
            "postgresql+asyncpg://u:p@h:5432/d",
        ),
        # Explicit non-default driver — pass through (operator knows best).
        (
            "postgresql+psycopg://u:p@h:5432/d",
            "postgresql+psycopg://u:p@h:5432/d",
        ),
    ],
)
def test_database_url_normalizes_to_asyncpg(raw, expected, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", raw)
    s = Settings()
    assert s.database_url == expected
