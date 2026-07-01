"""Async SQLAlchemy engine + session factory + FastAPI dependency."""
from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings

_settings = get_settings()

# NullPool in tests avoids cross-event-loop pool reuse under pytest-asyncio.
_engine_kwargs: dict = dict(echo=False, future=True)
if _settings.env == "test":
    _engine_kwargs["poolclass"] = NullPool
else:
    _engine_kwargs["pool_pre_ping"] = True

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
