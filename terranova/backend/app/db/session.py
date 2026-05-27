"""Async SQLAlchemy engine + session factory + FastAPI dependency."""
from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings

_settings = get_settings()

engine = create_async_engine(
    _settings.database_url,
    echo=False,
    future=True,
    pool_pre_ping=True,
)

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
