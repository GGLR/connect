from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings
from app.db.base import Base

_engine: object | None = None


def _get_engine():
    global _engine
    if _engine is None:
        if not settings.DATABASE_URL:
            return None
        _engine = create_async_engine(
            settings.DATABASE_URL,
            pool_pre_ping=True,
            connect_args={"prepare_threshold": None}
            if settings.DATABASE_URL.startswith("postgresql")
            else {},
            hide_parameters=True,
        )
    return _engine


_session_factory: async_sessionmaker | None = None


def _get_session_factory():
    global _session_factory
    if _session_factory is None:
        engine = _get_engine()
        if engine is None:
            return None
        _session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    return _session_factory


async def get_db() -> AsyncGenerator[AsyncSession | None, None]:
    factory = _get_session_factory()
    if factory is None:
        yield None
        return
    async with factory() as session:
        yield session


async def init_db() -> None:
    engine = _get_engine()
    if engine is None:
        return
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
