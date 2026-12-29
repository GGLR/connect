import asyncio
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

import app.models.activity  # noqa: F401
import app.models.auth  # noqa: F401
import app.models.complaint  # noqa: F401
import app.models.csr  # noqa: F401
import app.models.portal  # noqa: F401
import app.models.rate_limit  # noqa: F401
import app.models.user  # noqa: F401
import app.models.volunteer  # noqa: F401
import app.models.welfare  # noqa: F401
from alembic import context
from app.core.config import settings
from app.db.base import Base

config = None  # set by Alembic

target_metadata = Base.metadata


def get_url() -> str:
    return settings.DATABASE_URL_DIRECT or settings.DATABASE_URL_UNPOOLED or settings.DATABASE_URL


def run_migrations_offline() -> None:
    from alembic import context

    url = get_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    from alembic import context

    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = get_url()
    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        future=True,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    from alembic import context

    global config
    config = context.config
    if config.config_file_name is not None:
        fileConfig(config.config_file_name)
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
