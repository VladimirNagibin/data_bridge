"""
Исключения RabbitMQ / очередей сообщений.

Используются в :mod:`db.rabbit`: подключение, публикация, потребление.
"""

from __future__ import annotations

from .base import BaseAppException
from .enums import ErrorCode


class QueueError(BaseAppException):
    """Базовое исключение для ошибок очередей."""

    DEFAULT_MESSAGE = "Queue operation failed"
    error_code = ErrorCode.QUEUE_ERROR
    http_status = 503


class QueueConnectionError(QueueError):
    """Не удалось установить соединение с брокером."""

    DEFAULT_MESSAGE = "Failed to connect to message broker"
    error_code = ErrorCode.QUEUE_CONNECTION_ERROR


class QueueNotInitializedError(QueueError):
    """Обращение к брокеру до инициализации."""

    DEFAULT_MESSAGE = "Message broker not initialized"
    error_code = ErrorCode.QUEUE_NOT_INIT_ERROR
    http_status = 500


class QueuePublishError(QueueError):
    """Ошибка публикации сообщения."""

    DEFAULT_MESSAGE = "Failed to publish message"
    error_code = ErrorCode.QUEUE_PUBLISH_ERROR


class QueueConsumeError(QueueError):
    """Ошибка чтения/обработки сообщения из очереди."""

    DEFAULT_MESSAGE = "Failed to consume message"
    error_code = ErrorCode.QUEUE_CONSUME_ERROR
