"""
Исключения для работы с базой данных и каналами связи.

Используются в :mod:`db.postgres`: инициализация движка, транзакции и
сессии SQLAlchemy.
"""

from __future__ import annotations

from .base import BaseAppException
from .enums import ErrorCode


# ===== Базовое исключение БД =====
class DatabaseError(BaseAppException):
    """Базовое исключение для ошибок работы с БД."""

    DEFAULT_MESSAGE = "Database operation failed"
    error_code = ErrorCode.ERROR_WORKING_WITH_DB
    http_status = 500


class DatabaseConnectionError(DatabaseError):
    """Ошибка подключения к базе данных."""

    DEFAULT_MESSAGE = "Unable to connect to the database"
    error_code = ErrorCode.DB_CONNECTION_ERROR
    http_status = 503


class DatabaseLoadError(DatabaseError):
    """Ошибка при загрузке данных в БД (в том числе нарушение целостности)."""

    DEFAULT_MESSAGE = "Failed to load data into the database"
    error_code = ErrorCode.ERROR_LOADING_DATA_TO_DB
    http_status = 409


# ===== Каналы связи =====
class CommunicationError(DatabaseError):
    """Базовое исключение для ошибок коммуникационных каналов."""

    DEFAULT_MESSAGE = "Communication channel error"
    error_code = ErrorCode.DB_COMMUNICATION_ERROR


class CommunicationChannelTypeError(CommunicationError):
    """Некорректный тип канала связи."""

    DEFAULT_MESSAGE = "Invalid communication channel type"
    error_code = ErrorCode.DB_INVALID_COMMUNICATION_TYPE


class CommunicationChannelValueError(CommunicationError):
    """Некорректное значение канала связи."""

    DEFAULT_MESSAGE = "Invalid communication channel value"
    error_code = ErrorCode.DB_INVALID_COMMUNICATION_VALUE
