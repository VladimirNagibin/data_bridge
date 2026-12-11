"""
Redis-клиент приложения.

Один :class:`RedisManager` на процесс: пул соединений, проверка доступности,
информация о сервере и корректное закрытие. Клиент используется хранилищем
токенов, кешем и распределёнными блокировками.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from redis.asyncio import ConnectionPool, Redis
from redis.exceptions import AuthenticationError, RedisError
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError

from core import get_settings
from core.exceptions.redis import (
    RedisManagerAuthError,
    RedisManagerConnectionError,
    RedisManagerNotInitializedError,
    RedisManagerTimeoutError,
)
from core.logger import logger


if TYPE_CHECKING:
    from collections.abc import AsyncGenerator


# ===== Константы =====
REDIS_TIMEOUT = 5.0
HEALTH_CHECK_INTERVAL = 30
REDIS_DECODE_RESPONSES = True


class RedisManager:
    """Менеджер жизненного цикла подключения к Redis."""

    def __init__(self) -> None:
        self._redis: Redis | None = None
        self._connection_pool: ConnectionPool | None = None
        self._is_initialized = False
        self._is_shutting_down = False

    # ----- Публичные методы -----
    async def initialize(self) -> None:
        """
        Создаёт пул соединений и проверяет связь с Redis.

        Raises:
            RedisManagerConnectionError: Если Redis недоступен.
            RedisManagerAuthError: Если неверный пароль.
            RedisManagerNotInitializedError: При прочих ошибках Redis.
        """
        if self._is_initialized:
            logger.warning("Redis already initialized")
            return
        try:
            self._connection_pool = self._create_connection_pool()
            self._redis = Redis(connection_pool=self._connection_pool)
            await self._verify_connection()
            self._is_initialized = True
            logger.info(
                "Redis connection initialized",
                extra={"redis_host": get_settings().redis.host},
            )
        except AuthenticationError as e:
            logger.error("Redis authentication failed: %s", e, exc_info=True)
            await self._cleanup()
            raise RedisManagerAuthError(message="Redis authentication failed") from e
        except RedisConnectionError as e:
            logger.error("Failed to connect to Redis: %s", e, exc_info=True)
            await self._cleanup()
            raise RedisManagerConnectionError(
                message="Failed to connect to Redis"
            ) from e
        except RedisError as e:
            logger.error("Redis error during initialization: %s", e, exc_info=True)
            await self._cleanup()
            raise RedisManagerNotInitializedError(
                message="Redis client initialization failed"
            ) from e

    async def close(self) -> None:
        """Закрывает подключение к Redis и освобождает ресурсы."""
        if not self._is_initialized:
            return
        logger.info("Closing Redis connection...")
        await self._cleanup()
        logger.info("Redis connection closed")

    async def health_check(self) -> bool:
        """True, если Redis отвечает на ``PING``."""
        try:
            return await self._ping_connection()
        except RedisError:
            return False

    async def get_info(self) -> dict[str, Any]:
        """Возвращает метрики сервера Redis или словарь с ошибкой."""
        if not self._is_initialized or self._redis is None or self._is_shutting_down:
            return {"error": "Redis not initialized"}
        try:
            info: dict[str, Any] = await self._redis.info()
        except RedisError as e:
            logger.error("Failed to get Redis info: %s", e, exc_info=True)
            return {"error": str(e)}
        return {
            "version": info.get("redis_version"),
            "used_memory": info.get("used_memory_human"),
            "connected_clients": info.get("connected_clients"),
            "keyspace_hits": info.get("keyspace_hits"),
            "keyspace_misses": info.get("keyspace_misses"),
        }

    @property
    def client(self) -> Redis:
        """
        Активный клиент Redis.

        Raises:
            RedisManagerNotInitializedError: Если Redis не инициализирован
                или уже закрывается.
        """
        if not self._is_initialized or self._redis is None or self._is_shutting_down:
            raise RedisManagerNotInitializedError(
                message="Redis is not initialized. Call initialize() first."
            )
        return self._redis

    # ----- Приватные методы -----
    def _create_connection_pool(self) -> ConnectionPool:
        """Создаёт и настраивает пул соединений."""
        settings = get_settings().redis
        return ConnectionPool(
            host=settings.host,
            port=settings.port,
            db=settings.db,
            password=settings.password or None,
            decode_responses=REDIS_DECODE_RESPONSES,
            encoding="utf-8",
            socket_connect_timeout=settings.socket_timeout,
            socket_timeout=settings.socket_timeout,
            retry_on_timeout=True,
            health_check_interval=HEALTH_CHECK_INTERVAL,
            max_connections=settings.max_connections,
        )

    async def _verify_connection(self) -> None:
        """Проверяет соединение командой ``PING``."""
        if not self._redis:
            raise RedisManagerConnectionError(message="Redis client not created")
        try:
            await self._redis.ping()
        except RedisTimeoutError as e:
            raise RedisManagerTimeoutError(message="Redis ping timed out") from e
        except RedisConnectionError as e:
            raise RedisManagerConnectionError(message=f"Ping failed: {e}") from e

    async def _ping_connection(self) -> bool:
        """Отправляет ``PING`` и возвращает True при успехе."""
        if not self._redis or self._is_shutting_down:
            return False
        try:
            return bool(await self._redis.ping())
        except (RedisError, OSError, TimeoutError) as e:
            logger.debug("Redis ping failed: %s", e, exc_info=True)
            return False

    async def _cleanup(self) -> None:
        """Освобождает ресурсы: закрывает клиент и пул соединений."""
        if self._is_shutting_down:
            return
        self._is_shutting_down = True

        if self._redis is not None:
            try:
                await asyncio.wait_for(self._redis.aclose(), timeout=REDIS_TIMEOUT)
            except TimeoutError:
                logger.warning("Redis client close timeout, forcing cleanup")
            except RedisConnectionError, OSError:
                logger.debug("Redis client already disconnected")
            except Exception as e:  # noqa: BLE001 - очистка не должна падать
                logger.warning("Unexpected error during Redis client close: %s", e)
            finally:
                self._redis = None

        if self._connection_pool is not None:
            try:
                await asyncio.wait_for(
                    self._connection_pool.disconnect(), timeout=REDIS_TIMEOUT
                )
            except (TimeoutError, OSError) as e:
                logger.warning("Redis pool disconnect error: %s", e)
            finally:
                self._connection_pool = None

        self._is_initialized = False
        self._is_shutting_down = False


# ===== Глобальный экземпляр и функции =====
redis_manager = RedisManager()


async def init_redis() -> None:
    """Инициализирует Redis (вызывается при старте приложения)."""
    await redis_manager.initialize()


async def close_redis() -> None:
    """Закрывает Redis (вызывается при остановке приложения)."""
    await redis_manager.close()


async def get_redis() -> Redis:
    """
    Возвращает клиент Redis.

    Raises:
        RedisManagerNotInitializedError: Если Redis не инициализирован.
    """
    return redis_manager.client


async def redis_health_check() -> bool:
    """Проверка доступности Redis."""
    return await redis_manager.health_check()


async def get_redis_info() -> dict[str, Any]:
    """Метрики сервера Redis."""
    return await redis_manager.get_info()


async def get_redis_session() -> AsyncGenerator[Redis]:
    """
    Асинхронный генератор для ``Depends`` FastAPI.

    Соединение управляется менеджером и не закрывается здесь.
    """
    redis = await get_redis()
    try:
        yield redis
    except RedisError as e:
        logger.error("Redis operation failed: %s", e, exc_info=True)
        raise


__all__ = [
    "RedisManager",
    "close_redis",
    "get_redis",
    "get_redis_info",
    "get_redis_session",
    "init_redis",
    "redis_health_check",
    "redis_manager",
]
