"""
Хранилище токенов в Redis.

Токены хранятся в зашифрованном виде (Fernet) с TTL. Ключ строится как
``{token_type}:{user_id}:{provider}``, что позволяет держать токены
нескольких порталов/пользователей в одном Redis.
"""

from __future__ import annotations

import base64
import binascii
from typing import TYPE_CHECKING, Literal

from redis.exceptions import RedisError

from core import get_settings
from core.exceptions.app_token import (
    InvalidTokenTypeError,
    StorageConnectionError,
    TokenDeleteError,
    TokenSaveError,
)
from core.logger import logger


if TYPE_CHECKING:
    from redis.asyncio import Redis

    from .token_cipher import TokenCipher


# ===== Константы =====
TokenType = Literal["refresh_token", "access_token"]
DEFAULT_REFRESH_TTL = 15_552_000  # 180 дней
DEFAULT_ACCESS_TTL = 3600
VALID_TOKEN_TYPES: tuple[str, ...] = ("refresh_token", "access_token")


class TokenStorage:
    """Хранилище токенов с шифрованием на базе Redis."""

    def __init__(self, redis: Redis, token_cipher: TokenCipher) -> None:
        """
        Args:
            redis: Клиент Redis (decode_responses=True).
            token_cipher: Шифратор токенов.
        """
        self._redis = redis
        self._token_cipher = token_cipher

    async def save_token(
        self,
        token: str,
        token_type: TokenType,
        user_id: str | None = None,
        provider: str | None = None,
        expire_seconds: int = DEFAULT_REFRESH_TTL,
    ) -> None:
        """
        Сохраняет токен в Redis с шифрованием и TTL.

        Args:
            token: Исходный токен.
            token_type: Тип токена.
            user_id: Идентификатор пользователя (по умолчанию из настроек).
            provider: Провайдер авторизации (по умолчанию из настроек).
            expire_seconds: Время жизни в секундах.

        Raises:
            InvalidTokenTypeError: Если тип токена некорректен.
            TokenSaveError: При ошибке шифрования или сохранения.
            StorageConnectionError: При ошибке соединения с Redis.
        """
        self._validate_token_type(token_type)
        self._validate_token_not_empty(token)
        key = self._build_key(
            token_type,
            user_id or self._default_user_id(),
            provider or self._default_provider(),
        )
        ttl = self._normalize_ttl(expire_seconds)
        try:
            encrypted_token = await self._token_cipher.encrypt(token)
            # Fernet возвращает бинарные данные: храним их в base64,
            # чтобы Redis с decode_responses=True не повредил токен.
            payload = base64.urlsafe_b64encode(encrypted_token).decode("ascii")
            await self._redis.set(name=key, value=payload, ex=ttl)
        except StorageConnectionError, TokenSaveError:
            raise
        except RedisError as e:
            logger.error("Redis save error for %s: %s", key, e)
            raise StorageConnectionError(message="Token storage unavailable") from e
        except Exception as e:
            logger.error("Unexpected token save error for %s: %s", key, e)
            raise TokenSaveError(message="Token save operation failed") from e
        logger.debug("Token saved", extra={"token_type": token_type, "ttl": ttl})

    async def get_token(
        self,
        token_type: TokenType,
        user_id: str | None = None,
        provider: str | None = None,
    ) -> str | None:
        """
        Получает и расшифровывает токен.

        Args:
            token_type: Тип токена.
            user_id: Идентификатор пользователя.
            provider: Провайдер авторизации.

        Returns:
            Расшифрованный токен или ``None``, если токен не найден.

        Raises:
            InvalidTokenTypeError: Если тип токена некорректен.
            StorageConnectionError: При ошибке соединения с Redis.
        """
        self._validate_token_type(token_type)
        key = self._build_key(
            token_type,
            user_id or self._default_user_id(),
            provider or self._default_provider(),
        )
        try:
            stored = await self._redis.get(key)
            if stored is None:
                logger.debug("Token not found", extra={"token_type": token_type})
                return None
            raw = stored.encode("utf-8") if isinstance(stored, str) else stored
            try:
                encrypted_token = base64.urlsafe_b64decode(raw)
            except (binascii.Error, ValueError) as e:
                logger.error("Corrupted token payload for %s: %s", key, e)
                return None
            decrypted = await self._token_cipher.decrypt(encrypted_token)
        except RedisError as e:
            logger.error("Redis get error for %s: %s", key, e)
            raise StorageConnectionError(message="Token retrieval failed") from e
        except Exception as e:  # noqa: BLE001 - повреждённый токен не фатален
            logger.error("Unexpected token get error for %s: %s", key, e)
            return None
        return decrypted

    async def delete_token(
        self,
        token_type: TokenType,
        user_id: str | None = None,
        provider: str | None = None,
    ) -> bool:
        """
        Удаляет токен из хранилища.

        Args:
            token_type: Тип токена.
            user_id: Идентификатор пользователя.
            provider: Провайдер авторизации.

        Returns:
            True, если токен был удалён.

        Raises:
            InvalidTokenTypeError: Если тип токена некорректен.
            StorageConnectionError: При ошибке соединения с Redis.
            TokenDeleteError: При неожиданной ошибке удаления.
        """
        self._validate_token_type(token_type)
        key = self._build_key(
            token_type,
            user_id or self._default_user_id(),
            provider or self._default_provider(),
        )
        try:
            deleted_count = await self._redis.delete(key)
        except RedisError as e:
            logger.error("Redis delete error for %s: %s", key, e)
            raise StorageConnectionError(message="Token deletion failed") from e
        except Exception as e:
            logger.error("Unexpected token delete error for %s: %s", key, e)
            raise TokenDeleteError(message="Token delete operation failed") from e
        if deleted_count:
            logger.debug("Token deleted", extra={"token_type": token_type})
        return bool(deleted_count)

    # ----- Вспомогательные методы -----
    @staticmethod
    def _build_key(token_type: str, user_id: str, provider: str) -> str:
        """Формирует ключ Redis ``{token_type}:{user_id}:{provider}``."""
        return f"{token_type}:{user_id}:{provider}"

    @staticmethod
    def _default_user_id() -> str:
        """user_id по умолчанию — сервисный пользователь портала."""
        return str(get_settings().bitrix24.service_user_id)

    @staticmethod
    def _default_provider() -> str:
        """Провайдер по умолчанию из настроек."""
        return get_settings().bitrix24.default_provider

    @staticmethod
    def _validate_token_type(token_type: str) -> None:
        """Проверяет, что тип токена допустим."""
        if token_type not in VALID_TOKEN_TYPES:
            raise InvalidTokenTypeError(
                message=(
                    f"Invalid token type: {token_type}. "
                    f"Expected one of {VALID_TOKEN_TYPES}"
                )
            )

    @staticmethod
    def _validate_token_not_empty(token: str) -> None:
        """Проверяет, что токен не пустой."""
        if not token or not token.strip():
            raise TokenSaveError(message="Cannot save empty token")

    @staticmethod
    def _normalize_ttl(expire_seconds: int) -> int:
        """Гарантирует положительный TTL (минимум 1 секунда)."""
        return max(1, expire_seconds)
