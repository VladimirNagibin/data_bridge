"""
DI-контейнер интеграции с Bitrix24.

Лениво создаёт и кеширует синглтоны: Redis-клиент, шифратор токенов,
хранилище токенов, OAuth-клиент и REST API-клиент, а также клиенты
сущностей (по классу).

Инициализация защищена ``asyncio.Lock``: параллельные первые запросы
не создают дубликаты клиентов. При остановке приложения HTTP-соединения
закрываются.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any, TypeVar, cast

from redis.exceptions import RedisError

from core import get_settings
from core.exceptions.app_token import (
    CipherConfigurationError,
    TokenStorageInitError,
)
from core.exceptions.base import BaseAppException
from core.exceptions.bitrix24 import BitrixApiError, BitrixAuthError
from core.exceptions.bitrix24_container import (
    BitrixContainerInitError,
    BitrixEntityClientInitError,
)
from core.exceptions.redis import RedisManagerConnectionError
from core.logger import logger
from db.redis import get_redis as get_redis_client
from integrations.bitrix_services.base_bitrix_client import BaseBitrixEntityClient
from integrations.bitrix_services.bitrix_api_client import BitrixAPIClient
from integrations.bitrix_services.bitrix_oauth_client import BitrixOAuthClient
from services.token_services.token_cipher import TokenCipher
from services.token_services.token_storage import TokenStorage


if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable

    from redis.asyncio import Redis


# ===== Типы =====
EntityT = TypeVar("EntityT", bound=BaseBitrixEntityClient[Any, Any])


class DependencyBitrixContainer:
    """Контейнер зависимостей Bitrix24 с ленивой инициализацией."""

    def __init__(self) -> None:
        self._redis: Redis | None = None
        self._token_cipher: TokenCipher | None = None
        self._token_storage: TokenStorage | None = None
        self._oauth_client: BitrixOAuthClient | None = None
        self._api_client: BitrixAPIClient | None = None
        self._entity_clients: dict[type[Any], Any] = {}
        self._initialized = False
        self._lock: asyncio.Lock | None = None

    # ----- Публичные методы -----

    async def initialize(self) -> None:
        """
        Принудительная инициализация контейнера (при старте приложения).

        Raises:
            BitrixContainerInitError: При непредвиденной ошибке.
        """
        await self._ensure_initialized()

    async def shutdown(self) -> None:
        """Корректно освобождает ресурсы контейнера."""
        logger.info("Shutting down Bitrix24 dependency container")
        if self._api_client is not None:
            await self._api_client.aclose()
        if self._oauth_client is not None:
            await self._oauth_client.aclose()
        self._entity_clients.clear()
        self._token_storage = None
        self._token_cipher = None
        self._oauth_client = None
        self._api_client = None
        self._initialized = False
        # Redis-клиент закрывается менеджером Redis (db.redis), не здесь.

    async def get_redis(self) -> Redis:
        """Возвращает клиент Redis (синглтон)."""
        await self._ensure_initialized()
        return self._require_redis()

    async def get_token_cipher(self) -> TokenCipher:
        """Возвращает шифратор токенов (синглтон)."""
        await self._ensure_initialized()
        return await self._get_token_cipher_internal()

    async def get_token_storage(self) -> TokenStorage:
        """Возвращает хранилище токенов (синглтон)."""
        await self._ensure_initialized()
        return await self._get_token_storage_internal()

    async def get_oauth_client(self) -> BitrixOAuthClient:
        """Возвращает OAuth-клиент Bitrix24 (синглтон)."""
        await self._ensure_initialized()
        return await self._get_oauth_client_internal()

    async def get_api_client(self) -> BitrixAPIClient:
        """Возвращает REST API-клиент Bitrix24 (синглтон)."""
        await self._ensure_initialized()
        return await self._get_api_client_internal()

    async def get_entity_client(self, entity_class: type[EntityT]) -> EntityT:
        """
        Возвращает клиент конкретной сущности Bitrix24.

        Args:
            entity_class: Класс клиента (наследник BaseBitrixEntityClient).

        Returns:
            Экземпляр клиента сущности.

        Raises:
            BitrixEntityClientInitError: Если класс не является клиентом
                сущности или создание не удалось.
        """
        await self._ensure_initialized()
        if not issubclass(entity_class, BaseBitrixEntityClient):
            raise BitrixEntityClientInitError(
                message=(
                    "entity_class must be a subclass of BaseBitrixEntityClient, "
                    f"got {entity_class}"
                )
            )
        if entity_class not in self._entity_clients:
            async with self._get_lock():
                if entity_class not in self._entity_clients:
                    try:
                        api_client = await self._get_api_client_internal()
                        logger.debug(
                            "Creating entity client: %s", entity_class.__name__
                        )
                        self._entity_clients[entity_class] = entity_class(api_client)
                    except BaseAppException:
                        raise
                    except Exception as e:
                        logger.exception(
                            "Failed to create entity client %s",
                            entity_class.__name__,
                        )
                        raise BitrixEntityClientInitError(
                            message=f"Unexpected error: {e}"
                        ) from e
        return cast("EntityT", self._entity_clients[entity_class])

    # ----- Приватные методы -----

    def _get_lock(self) -> asyncio.Lock:
        """Лениво создаёт блокировку внутри активного event loop."""
        if self._lock is None:
            self._lock = asyncio.Lock()
        return self._lock

    async def _ensure_initialized(self) -> None:
        """Гарантирует однократную инициализацию контейнера."""
        if self._initialized:
            return
        async with self._get_lock():
            if self._initialized:
                return  # type: ignore[unreachable]  # double-checked lock
            await self._initialize()

    async def _initialize(self) -> None:
        """
        Создаёт базовые зависимости.

        Raises:
            BitrixContainerInitError: При непредвиденной ошибке.
        """
        logger.info("Initializing Bitrix24 dependency container")
        try:
            await self._get_redis_internal()
            await self._get_api_client_internal()
            self._initialized = True
        except BaseAppException:
            logger.exception("Failed to initialize Bitrix24 dependency container")
            raise
        except Exception as e:
            logger.exception("Unexpected error in Bitrix24 container init")
            raise BitrixContainerInitError(message=f"Unexpected error: {e}") from e
        logger.info("Bitrix24 dependency container initialized")

    def _require_redis(self) -> Redis:
        """Возвращает Redis-клиент или поднимает доменную ошибку."""
        if self._redis is None:
            raise RedisManagerConnectionError(message="Redis client is not ready")
        return self._redis

    async def _get_redis_internal(self) -> Redis:
        """Создаёт Redis-клиент (без проверки инициализации контейнера)."""
        if self._redis is None:
            logger.debug("Creating Redis client for Bitrix24 container")
            try:
                redis = await get_redis_client()
                await cast("Any", redis).ping()
            except BaseAppException:
                raise
            except RedisError as e:
                logger.error("Failed to initialize Redis client: %s", e)
                raise RedisManagerConnectionError(
                    message=f"Redis connection failed: {e}"
                ) from e
            except Exception as e:
                logger.exception("Unexpected error initializing Redis client")
                raise RedisManagerConnectionError(
                    message=f"Unexpected error: {e}"
                ) from e
            self._redis = redis
        return self._redis

    async def _get_token_cipher_internal(self) -> TokenCipher:
        """Создаёт шифратор токенов."""
        if self._token_cipher is None:
            try:
                self._token_cipher = TokenCipher(get_settings().encryption_key)
            except BaseAppException:
                raise
            except Exception as e:
                logger.exception("Failed to initialize token cipher")
                raise CipherConfigurationError(message=f"Unexpected error: {e}") from e
        return self._token_cipher

    async def _get_token_storage_internal(self) -> TokenStorage:
        """Создаёт хранилище токенов."""
        if self._token_storage is None:
            try:
                redis = await self._get_redis_internal()
                cipher = await self._get_token_cipher_internal()
                self._token_storage = TokenStorage(redis, cipher)
            except BaseAppException:
                raise
            except Exception as e:
                logger.exception("Failed to initialize token storage")
                raise TokenStorageInitError(message=f"Unexpected error: {e}") from e
        return self._token_storage

    async def _get_oauth_client_internal(self) -> BitrixOAuthClient:
        """Создаёт OAuth-клиент Bitrix24."""
        if self._oauth_client is None:
            try:
                token_storage = await self._get_token_storage_internal()
                self._oauth_client = BitrixOAuthClient(token_storage=token_storage)
            except BaseAppException:
                raise
            except Exception as e:
                logger.exception("Failed to initialize OAuth client")
                raise BitrixAuthError(message=f"Unexpected error: {e}") from e
        return self._oauth_client

    async def _get_api_client_internal(self) -> BitrixAPIClient:
        """Создаёт REST API-клиент Bitrix24."""
        if self._api_client is None:
            try:
                oauth_client = await self._get_oauth_client_internal()
                self._api_client = BitrixAPIClient(oauth_client=oauth_client)
            except BaseAppException:
                raise
            except Exception as e:
                logger.exception("Failed to initialize API client")
                raise BitrixApiError(message=f"Unexpected error: {e}") from e
        return self._api_client


# ===== Глобальный экземпляр =====
_container = DependencyBitrixContainer()


# ===== FastAPI-зависимости =====
async def get_dependency_container() -> AsyncGenerator[DependencyBitrixContainer]:
    """Зависимость: глобальный контейнер (не закрывается после запроса)."""
    yield _container


async def get_redis() -> AsyncGenerator[Redis]:
    """Зависимость: клиент Redis."""
    yield await _container.get_redis()


async def get_token_cipher() -> AsyncGenerator[TokenCipher]:
    """Зависимость: шифратор токенов."""
    yield await _container.get_token_cipher()


async def get_token_storage() -> AsyncGenerator[TokenStorage]:
    """Зависимость: хранилище токенов."""
    yield await _container.get_token_storage()


async def get_oauth_client() -> AsyncGenerator[BitrixOAuthClient]:
    """Зависимость: OAuth-клиент Bitrix24."""
    yield await _container.get_oauth_client()


async def get_api_client() -> AsyncGenerator[BitrixAPIClient]:
    """Зависимость: REST API-клиент Bitrix24."""
    yield await _container.get_api_client()


def provide_entity_client[T: BaseBitrixEntityClient[Any, Any]](
    entity_class: type[T],
) -> Callable[[], AsyncGenerator[T]]:
    """
    Фабрика зависимости для клиента сущности.

    Args:
        entity_class: Класс клиента сущности.

    Returns:
        Асинхронный генератор для ``Depends``.
    """

    async def _get_entity_client() -> AsyncGenerator[T]:
        yield await _container.get_entity_client(entity_class)

    return _get_entity_client


# ===== Управление жизненным циклом =====
async def initialize_bitrix_container() -> None:
    """Инициализирует контейнер при старте приложения."""
    await _container.initialize()


async def shutdown_bitrix_container() -> None:
    """Освобождает ресурсы контейнера при остановке приложения."""
    await _container.shutdown()
