"""
Окружение Alembic.

DSN берётся из настроек приложения (``POSTGRES_*``), поэтому миграции
в контейнере и в разработке используют одно и то же подключение.
Метаданные — ``db.postgres.Base``; модели подключаются автоматически,
если пакет ``models`` уже существует (появится на следующем этапе).
"""

from __future__ import annotations

import asyncio
from contextlib import suppress
from logging.config import fileConfig
from typing import TYPE_CHECKING

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import create_async_engine

from core import get_settings
from db.postgres import Base


if TYPE_CHECKING:
    from sqlalchemy.engine import Connection


# Подключение моделей к метаданным (когда пакет появится).
with suppress(ImportError):  # pragma: no cover - зависит от этапа разработки
    import models  # type: ignore[import-not-found]  # noqa: F401


config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata
DATABASE_URL = get_settings().dsn


def run_migrations_offline() -> None:
    """Выполняет миграции в offline-режиме (генерация SQL)."""
    context.configure(
        url=DATABASE_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """Выполняет миграции на синхронном соединении."""
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Открывает асинхронное соединение и запускает миграции."""
    connectable = create_async_engine(
        DATABASE_URL,
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    """Выполняет миграции в online-режиме (asyncpg)."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
