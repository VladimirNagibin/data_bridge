"""
RabbitMQ: публикация событий интеграций.

Платформа использует topic-exchange: события маршрутизируются по ключам
вида ``bitrix24.deal.updated``, ``telegram.message.received`` и т.п.
Подключение устойчивое (``connect_robust``) — при разрыве aio-pika
переподключается сам, публикация поднимает соединение лениво.

RabbitMQ не обязателен для запуска: если ``RABBIT_ENABLED=false`` или
брокер недоступен, приложение работает, а health-check сообщает
``degraded``.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import aio_pika
from aio_pika import (
    DeliveryMode,
    ExchangeType,
    Message,
)
from aio_pika.exceptions import AMQPError, ChannelClosed, ConnectionClosed

from core import get_settings
from core.exceptions.queue import (
    QueueConnectionError,
    QueueNotInitializedError,
    QueuePublishError,
)
from core.logger import logger


if TYPE_CHECKING:
    from aio_pika.abc import (
        AbstractExchange,
        AbstractQueue,
        AbstractRobustChannel,
        AbstractRobustConnection,
    )


# ===== Константы =====
DEFAULT_CONTENT_TYPE = "application/json"


class RabbitManager:
    """Менеджер соединения, канала и топологии RabbitMQ."""

    def __init__(self) -> None:
        self._connection: AbstractRobustConnection | None = None
        self._channel: AbstractRobustChannel | None = None
        self._exchange: AbstractExchange | None = None
        self._queue: AbstractQueue | None = None
        self._initialized = False

    # ----- Публичные методы -----
    async def initialize(self) -> None:
        """
        Устанавливает соединение, создаёт exchange, очередь и binding.

        Raises:
            QueueConnectionError: Если брокер недоступен.
        """
        if not get_settings().rabbitmq.enabled:
            logger.info("RabbitMQ integration disabled (RABBIT_ENABLED=false)")
            return
        if self._initialized:
            logger.warning("RabbitMQ already initialized")
            return

        settings = get_settings().rabbitmq
        try:
            self._connection = await aio_pika.connect_robust(
                settings.url,
                timeout=settings.connect_timeout,
            )
            self._channel = await self._connection.channel()
            self._exchange = await self._channel.declare_exchange(
                settings.exchange,
                ExchangeType.TOPIC,
                durable=True,
            )
            self._queue = await self._channel.declare_queue(
                settings.queue,
                durable=True,
            )
            await self._queue.bind(self._exchange, routing_key="#")
            self._initialized = True
            logger.info(
                "RabbitMQ connection initialized",
                extra={
                    "exchange": settings.exchange,
                    "queue": settings.queue,
                },
            )
        except (AMQPError, OSError, TimeoutError) as e:
            logger.error("Failed to connect to RabbitMQ: %s", e)
            await self._cleanup()
            raise QueueConnectionError(
                message="Failed to connect to RabbitMQ",
                details={"error": str(e)},
            ) from e

    async def close(self) -> None:
        """Закрывает канал и соединение."""
        if self._connection is None:
            return
        logger.info("Closing RabbitMQ connection...")
        await self._cleanup()
        logger.info("RabbitMQ connection closed")

    async def publish_json(
        self,
        payload: dict[str, Any],
        *,
        routing_key: str | None = None,
        headers: dict[str, Any] | None = None,
        persistent: bool = True,
    ) -> None:
        """
        Публикует JSON-событие в exchange.

        Args:
            payload: Тело события.
            routing_key: Ключ маршрутизации (по умолчанию из настроек).
            headers: Заголовки AMQP-сообщения.
            persistent: Сохранять сообщение на диске брокера.

        Raises:
            QueueNotInitializedError: Если брокер не инициализирован.
            QueuePublishError: При ошибке публикации.
        """
        if not self._initialized or self._exchange is None:
            raise QueueNotInitializedError(message="RabbitMQ is not initialized")
        key = routing_key or get_settings().rabbitmq.routing_key
        delivery_mode = (
            DeliveryMode.PERSISTENT if persistent else DeliveryMode.NOT_PERSISTENT
        )
        try:
            message = Message(
                body=json.dumps(payload, ensure_ascii=False, default=str).encode(),
                content_type=DEFAULT_CONTENT_TYPE,
                delivery_mode=delivery_mode,
                headers=headers or {},
            )
            await self._exchange.publish(message, routing_key=key)
        except (AMQPError, ChannelClosed, ConnectionClosed) as e:
            logger.error("Failed to publish message to RabbitMQ: %s", e)
            raise QueuePublishError(
                message="Failed to publish message",
                details={"routing_key": key, "error": str(e)},
            ) from e
        logger.debug("Message published to RabbitMQ", extra={"routing_key": key})

    async def health_check(self) -> bool:
        """True, если соединение открыто."""
        if not get_settings().rabbitmq.enabled:
            return True  # интеграция отключена — не считаем это проблемой
        return bool(
            self._initialized
            and self._connection is not None
            and not self._connection.is_closed
        )

    # ----- Приватные методы -----
    async def _cleanup(self) -> None:
        """Закрывает канал и соединение, игнорируя ошибки закрытия."""
        self._initialized = False
        self._exchange = None
        self._queue = None
        if self._channel is not None:
            try:
                await self._channel.close()
            except (AMQPError, OSError) as e:
                logger.debug("RabbitMQ channel close error: %s", e)
            finally:
                self._channel = None
        if self._connection is not None:
            try:
                await self._connection.close()
            except (AMQPError, OSError) as e:
                logger.debug("RabbitMQ connection close error: %s", e)
            finally:
                self._connection = None


# ===== Глобальный экземпляр и функции =====
rabbit_manager = RabbitManager()


async def init_rabbit() -> None:
    """Инициализирует RabbitMQ (при старте приложения)."""
    await rabbit_manager.initialize()


async def close_rabbit() -> None:
    """Закрывает RabbitMQ (при остановке приложения)."""
    await rabbit_manager.close()


async def publish_event(
    payload: dict[str, Any],
    *,
    routing_key: str | None = None,
    headers: dict[str, Any] | None = None,
) -> None:
    """Публикует событие интеграции в RabbitMQ."""
    await rabbit_manager.publish_json(payload, routing_key=routing_key, headers=headers)


async def rabbit_health_check() -> bool:
    """Проверка доступности брокера."""
    return await rabbit_manager.health_check()


__all__ = [
    "RabbitManager",
    "close_rabbit",
    "init_rabbit",
    "publish_event",
    "rabbit_health_check",
    "rabbit_manager",
]
