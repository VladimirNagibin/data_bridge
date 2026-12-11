"""
Исключения Redis-клиента.

Используются в :mod:`db.redis` и в хранилище токенов: подключение,
аутентификация, таймауты, обращение к неинициализированному клиенту.
"""

from __future__ import annotations

from .base import BaseAppException
from .enums import ErrorCode


class RedisManagerError(BaseAppException):
    """Базовое исключение для ошибок Redis клиента."""

    DEFAULT_MESSAGE = "Redis operation failed"
    error_code = ErrorCode.REDIS_CLIENT_ERROR
    http_status = 503


class RedisManagerConnectionError(RedisManagerError):
    """Ошибка подключения к Redis (сеть, отказ соединения)."""

    DEFAULT_MESSAGE = "Failed to connect to Redis"
    error_code = ErrorCode.REDIS_CONNECTION_ERROR


class RedisManagerAuthError(RedisManagerError):
    """Ошибка аутентификации в Redis."""

    DEFAULT_MESSAGE = "Redis authentication failed"
    error_code = ErrorCode.REDIS_AUTH_ERROR
    http_status = 500


class RedisManagerNotInitializedError(RedisManagerError):
    """Обращение к клиенту до вызова ``initialize()``."""

    DEFAULT_MESSAGE = "Redis client not initialized"
    error_code = ErrorCode.REDIS_NOT_INIT_ERROR
    http_status = 500


class RedisManagerTimeoutError(RedisManagerError):
    """Превышено время ожидания операции Redis."""

    DEFAULT_MESSAGE = "Redis operation timeout"
    error_code = ErrorCode.REDIS_TIME_OUT_ERROR
    http_status = 504
