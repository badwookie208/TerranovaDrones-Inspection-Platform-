"""Async SQLAlchemy engine + session factory + FastAPI dependency."""
from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings

_settings = get_settings()

# NullPool everywhere. In tests it avoids cross-event-loop pool reuse under
# pytest-asyncio. In prod it's the connection config that reliably talks to
# Render's managed Postgres over TLS: the pooled engine with pool_pre_ping hit
# "connection was closed in the middle of operation" at runtime while alembic's
# NullPool connected fine on the identical URL/credential (2026-07-01 incident).
# Fresh connection per checkout is acceptable at pre-pilot volume; revisit
# pooling once traffic warrants and the root interaction is understood.
_engine_kwargs: dict = dict(echo=False, future=True, poolclass=NullPool)

# Managed Postgres (Render) requires TLS; asyncpg needs an explicit ssl
# arg. Empty for loopback dev/test. See Settings.db_connect_args.
_connect_args = _settings.db_connect_args
if _connect_args:
    _engine_kwargs["connect_args"] = _connect_args

engine = create_async_engine(_settings.database_url, **_engine_kwargs)

AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding an async session.

    Routes/services must call `await session.commit()` after mutations.
    The `async with` block handles close-and-cleanup automatically; on an
    unhandled exception the session is rolled back by SQLAlchemy.
    """
    async with AsyncSessionLocal() as session:
        yield session
