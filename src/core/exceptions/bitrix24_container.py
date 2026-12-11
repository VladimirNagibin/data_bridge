"""
Исключения DI-контейнера Bitrix24.

Контейнер (:mod:`dependencies.bitrix_container`) создаёт и кеширует
OAuth-клиент, API-клиент и клиенты сущностей; ошибки этих этапов
наследуются от ``BitrixContainerError``.
"""

from __future__ import annotations

from .base import BaseAppException
from .enums import ErrorCode


class BitrixContainerError(BaseAppException):
    """Базовое исключение для ошибок контейнера зависимостей Bitrix."""

    DEFAULT_MESSAGE = "Bitrix dependency container error"
    error_code = ErrorCode.BITRIX_CONTAINER_ERROR
    http_status = 500


class BitrixContainerInitError(BitrixContainerError):
    """Ошибка инициализации контейнера зависимостей Bitrix."""

    DEFAULT_MESSAGE = "Bitrix dependency container initialization failed"
    error_code = ErrorCode.BITRIX_CONTAINER_INIT_ERROR


class BitrixEntityClientInitError(BitrixContainerError):
    """Ошибка создания клиента конкретной сущности Bitrix."""

    DEFAULT_MESSAGE = "Bitrix entity client initialization failed"
    error_code = ErrorCode.BITRIX_CONTAINER_ENTITY_INIT_ERROR
