"""
Инфраструктура БД: базовый класс моделей и менеджер SQLAlchemy.

Модуль не содержит моделей (они появятся отдельным этапом), но даёт всё
необходимое для них: декларативную базу с общими полями, асинхронный
движок, фабрику сессий, управление транзакциями и health-check.

Работа с БД строго асинхронная: синхронных вызовов в event loop нет.
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from typing import TYPE_CHECKING, Any

import sqlalchemy as sa
from sqlalchemy import false, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.exc import DatabaseError as SQLAlchemyDatabaseError
from sqlalchemy.exc import (
    IntegrityError,
    OperationalError,
    SQLAlchemyError,
)
from sqlalchemy.ext.asyncio import (
    AsyncAttrs,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from core import get_settings
from core.exceptions.database import (
    DatabaseConnectionError,
    DatabaseError,
    DatabaseLoadError,
)
from core.logger import logger


if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator

    from sqlalchemy.ext.asyncio import AsyncEngine


# ===== Константы =====
ENGINE_COMMAND_TIMEOUT = 60  # секунды (asyncpg)
ENGINE_STATEMENT_TIMEOUT = "30000"  # миллисекунды (PostgreSQL)
HEALTH_CHECK_QUERY = "SELECT 1"


# ===== Базовый класс моделей =====
class Base(AsyncAttrs, DeclarativeBase):
    """
    Абстрактный базовый класс для всех моделей SQLAlchemy.

    Содержит общие поля: ``internal_id``, ``created_at``, ``updated_at``,
    ``is_deleted``. Модели-наследники создаются отдельным этапом.
    """

    __abstract__ = True

    internal_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=func.gen_random_uuid(),
        comment="Уникальный идентификатор",
    )
    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(),
        comment="Дата и время создания",
    )
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(),
        onupdate=func.now(),
        comment="Дата и время последнего обновления",
    )
    is_deleted: Mapped[bool] = mapped_column(
        server_default=false(),
        default=False,
        comment="Флаг удаления",
    )


# ===== Конфигурация БД =====
class DatabaseConfig:
    """Конфигурация подключения к БД (DSN, пул, таймауты)."""

    def __init__(self) -> None:
        settings = get_settings()
        self.dsn: str = settings.dsn
        self.echo: bool = settings.database.echo
        self.pool_size: int = settings.database.pool_size
        self.max_overflow: int = settings.database.max_overflow
        self.pool_timeout: float = settings.database.pool_timeout
        self.pool_recycle: int = settings.database.pool_recycle
        self.pool_pre_ping: bool = True

    def is_postgres(self) -> bool:
        """True, если используется PostgreSQL."""
        return "postgresql" in self.dsn

    def build_connect_args(self) -> dict[str, Any]:
        """Формирует ``connect_args`` в зависимости от типа БД."""
        if not self.is_postgres():
            return {}
        return {
            "command_timeout": ENGINE_COMMAND_TIMEOUT,
            "server_settings": {
                "jit": "off",
                "statement_timeout": ENGINE_STATEMENT_TIMEOUT,
                "application_name": "data_bridge",
            },
        }


# ===== Менеджер БД =====
class DatabaseManager:
    """
    Менеджер жизненного цикла подключения к БД.

    Управляет движком (Engine) и фабрикой сессий (Session Factory).
    """

    def __init__(self, config: DatabaseConfig) -> None:
        self._config = config
        self._engine: AsyncEngine | None = None
        self._session_factory: async_sessionmaker[AsyncSession] | None = None
        self._initialized = False

    # ----- Публичные методы -----
    async def initialize(self) -> None:
        """
        Инициализирует движок, проверяет соединение и создаёт фабрику сессий.

        Raises:
            DatabaseConnectionError: Если БД недоступна.
            DatabaseError: При ошибках конфигурации движка.
        """
        if self._initialized:
            logger.warning("Database already initialized")
            return
        try:
            self._create_engine()
            await self._test_connection()
            self._create_session_factory()
            self._initialized = True
            logger.info(
                "Database connection initialized",
                extra={
                    "db_host": self._config.dsn.rsplit("@", 1)[-1],
                    "pool_size": self._config.pool_size,
                },
            )
        except OperationalError as e:
            logger.error("Database connection failed: %s", e, exc_info=True)
            raise DatabaseConnectionError(
                message="Cannot connect to database",
                details={"error": str(e)},
            ) from e
        except SQLAlchemyError as e:
            logger.error("Database engine init error: %s", e, exc_info=True)
            raise DatabaseError(
                message="Database engine initialization failed",
                details={"error": str(e)},
            ) from e
        except Exception as e:
            logger.error("Unexpected error during DB init: %s", e, exc_info=True)
            raise DatabaseError(
                message="Unexpected database initialization error",
                details={"error": str(e)},
            ) from e

    async def dispose(self) -> None:
        """Корректно закрывает соединения и освобождает ресурсы."""
        if not self._initialized:
            return
        logger.info("Disposing database engine...")
        try:
            if self._engine is not None:
                await self._engine.dispose()
        except SQLAlchemyError as e:
            logger.error("Error during engine dispose: %s", e)
        finally:
            self._initialized = False
            self._engine = None
            self._session_factory = None
            logger.info("Database engine disposed")

    async def is_healthy(self) -> bool:
        """True, если БД отвечает на простой запрос."""
        if not self._initialized or self._engine is None:
            return False
        try:
            async with self._engine.connect() as conn:
                await conn.execute(sa.text(HEALTH_CHECK_QUERY))
        except (OperationalError, SQLAlchemyError) as e:
            logger.warning("Database health check failed: %s", e)
            return False
        return True

    # ----- Прокси-свойства -----
    @property
    def engine(self) -> AsyncEngine:
        """
        Движок БД.

        Raises:
            DatabaseError: Если менеджер не инициализирован.
        """
        if not self._initialized or self._engine is None:
            raise DatabaseError(
                message="Database not initialized. Call initialize() first."
            )
        return self._engine

    @property
    def session_factory(self) -> async_sessionmaker[AsyncSession]:
        """
        Фабрика сессий.

        Raises:
            DatabaseError: Если менеджер не инициализирован.
        """
        if not self._initialized or self._session_factory is None:
            raise DatabaseError(
                message="Database not initialized. Call initialize() first."
            )
        return self._session_factory

    # ----- Приватные методы -----
    def _create_engine(self) -> None:
        """Создаёт асинхронный движок (без проверки соединения)."""
        self._engine = create_async_engine(
            self._config.dsn,
            echo=self._config.echo,
            pool_pre_ping=self._config.pool_pre_ping,
            pool_size=self._config.pool_size,
            max_overflow=self._config.max_overflow,
            pool_timeout=self._config.pool_timeout,
            pool_recycle=self._config.pool_recycle,
            connect_args=self._config.build_connect_args(),
        )

    async def _test_connection(self) -> None:
        """Проверяет соединение простым запросом."""
        if self._engine is None:
            raise DatabaseError(message="Engine not created")
        try:
            async with self._engine.connect() as conn:
                await conn.execute(sa.text(HEALTH_CHECK_QUERY))
        except OperationalError as e:
            raise DatabaseConnectionError(
                message="Connection test failed (SELECT 1)",
                details={"error": str(e)},
            ) from e
        except SQLAlchemyError as e:
            raise DatabaseError(
                message=f"Connection test error: {e}",
                details={"error": str(e)},
            ) from e

    def _create_session_factory(self) -> None:
        """Создаёт фабрику асинхронных сессий."""
        if self._engine is None:
            raise DatabaseError(message="Engine not created")
        self._session_factory = async_sessionmaker(
            self._engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )


# ===== Глобальный экземпляр =====
db_manager = DatabaseManager(DatabaseConfig())


# ===== Сессии =====
@asynccontextmanager
async def get_session() -> AsyncIterator[AsyncSession]:
    """
    Асинхронная сессия SQLAlchemy с управлением транзакцией.

    COMMIT при успехе, ROLLBACK при ошибке, закрытие сессии — всегда.

    Raises:
        DatabaseConnectionError: При проблемах с сетью/подключением.
        DatabaseLoadError: При нарушении целостности данных.
        DatabaseError: При прочих ошибках БД.
    """
    session: AsyncSession = db_manager.session_factory()
    try:
        logger.debug("Starting new DB session")
        yield session
        await session.commit()
        logger.debug("DB session committed successfully")
    except OperationalError as e:
        await session.rollback()
        logger.error("Database connection error, rollback: %s", e)
        raise DatabaseConnectionError(
            message="Database connection lost during operation",
            details={"original_error": str(e)},
        ) from e
    except IntegrityError as e:
        await session.rollback()
        logger.error("Database integrity error, rollback: %s", e)
        raise DatabaseLoadError(
            message="Data integrity constraint violated",
            details={"original_error": str(e)},
        ) from e
    except SQLAlchemyDatabaseError as e:
        await session.rollback()
        logger.error("Database execution error, rollback: %s", e)
        raise DatabaseError(
            message="Database operation failed",
            details={"original_error": str(e)},
        ) from e
    except Exception:
        await session.rollback()
        logger.exception("Unexpected error in DB session, rollback")
        raise
    finally:
        await session.close()
        logger.debug("DB session closed")


async def get_session_generator() -> AsyncGenerator[AsyncSession]:
    """
    Генератор сессий для ``Depends`` FastAPI.

    Usage:
        ``session: AsyncSession = Depends(get_session_generator)``
    """
    async with get_session() as session:
        yield session


# ===== Утилиты разработки =====
async def create_database_tables() -> None:
    """Создаёт все таблицы по метаданным моделей (только для разработки)."""
    engine = db_manager.engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Database schema created from metadata")


async def drop_database_tables() -> None:
    """Удаляет все таблицы по метаданным моделей (только для разработки)."""
    engine = db_manager.engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    logger.warning("Database schema dropped")


# ===== Health-check =====
class DatabaseHealthCheck:
    """Утилиты мониторинга состояния базы данных."""

    @staticmethod
    async def is_healthy() -> bool:
        """True, если БД отвечает на ``SELECT 1``."""
        return await db_manager.is_healthy()

    @staticmethod
    async def get_connection_info() -> dict[str, Any]:
        """Информация о настройках подключения (без пароля)."""
        config = db_manager._config
        return {
            "host": config.dsn.rsplit("@", 1)[-1],
            "pool_size": config.pool_size,
            "max_overflow": config.max_overflow,
            "pool_timeout": config.pool_timeout,
        }
