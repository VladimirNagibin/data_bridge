"""
Исключения интеграций (Telegram, WhatsApp, email, webhooks, внешние API).

Каждая ошибка несёт ``provider`` — имя интеграции. Это позволяет
маршрутизировать алерты и фильтровать события в Seq по конкретному каналу.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from .base import BaseAppException
from .enums import ErrorCode


class Provider(StrEnum):
    """Идентификаторы интеграций платформы."""

    BITRIX24 = "bitrix24"
    TELEGRAM = "telegram"
    WHATSAPP = "whatsapp"
    EMAIL = "email"
    WEBHOOK = "webhook"
    API = "api"
    QUEUE = "queue"


class IntegrationError(BaseAppException):
    """Базовое исключение для ошибок интеграций."""

    DEFAULT_MESSAGE = "Integration error"
    error_code = ErrorCode.INTEGRATION_ERROR
    http_status = 502
    provider: Provider | str = Provider.API

    def __init__(
        self,
        message: str | None = None,
        details: Any | None = None,
        status_code: int | None = None,
        provider: Provider | str | None = None,
    ) -> None:
        if provider is not None:
            self.provider = provider
        super().__init__(
            error_code=self.error_code,
            message=message or self.DEFAULT_MESSAGE,
            details=details,
            status_code=status_code,
        )

    def to_dict(self) -> dict[str, Any]:
        """Дополняет ответ API идентификатором интеграции."""
        payload = super().to_dict()
        payload["provider"] = str(self.provider)
        return payload


class IntegrationNotConfiguredError(IntegrationError):
    """Интеграция не настроена (нет токена, URL или ключа)."""

    DEFAULT_MESSAGE = "Integration is not configured"
    error_code = ErrorCode.INTEGRATION_NOT_CONFIGURED
    http_status = 503


class IntegrationUnavailableError(IntegrationError):
    """Внешний сервис недоступен."""

    DEFAULT_MESSAGE = "Integration is unavailable"
    error_code = ErrorCode.INTEGRATION_UNAVAILABLE
    http_status = 503


class IntegrationTimeoutError(IntegrationError):
    """Внешний сервис не ответил вовремя."""

    DEFAULT_MESSAGE = "Integration request timed out"
    error_code = ErrorCode.INTEGRATION_TIMEOUT
    http_status = 504


class IntegrationRateLimitedError(IntegrationError):
    """Превышен лимит запросов внешнего сервиса."""

    DEFAULT_MESSAGE = "Integration rate limit exceeded"
    error_code = ErrorCode.INTEGRATION_RATE_LIMITED
    http_status = 429


# ===== Telegram =====
class TelegramError(IntegrationError):
    """Базовая ошибка Telegram Bot API."""

    DEFAULT_MESSAGE = "Telegram error"
    error_code = ErrorCode.TELEGRAM_ERROR
    provider = Provider.TELEGRAM


class TelegramAuthError(TelegramError):
    """Неверный токен бота или нет доступа."""

    DEFAULT_MESSAGE = "Telegram authentication failed"
    error_code = ErrorCode.TELEGRAM_AUTH_ERROR
    http_status = 401


class TelegramSendError(TelegramError):
    """Не удалось отправить сообщение."""

    DEFAULT_MESSAGE = "Failed to send Telegram message"
    error_code = ErrorCode.TELEGRAM_SEND_ERROR


# ===== WhatsApp =====
class WhatsAppError(IntegrationError):
    """Базовая ошибка WhatsApp Cloud API."""

    DEFAULT_MESSAGE = "WhatsApp error"
    error_code = ErrorCode.WHATSAPP_ERROR
    provider = Provider.WHATSAPP


class WhatsAppAuthError(WhatsAppError):
    """Неверный access token WhatsApp."""

    DEFAULT_MESSAGE = "WhatsApp authentication failed"
    error_code = ErrorCode.WHATSAPP_AUTH_ERROR
    http_status = 401


class WhatsAppSendError(WhatsAppError):
    """Не удалось отправить сообщение WhatsApp."""

    DEFAULT_MESSAGE = "Failed to send WhatsApp message"
    error_code = ErrorCode.WHATSAPP_SEND_ERROR


# ===== Email =====
class EmailError(IntegrationError):
    """Базовая ошибка почтовой интеграции."""

    DEFAULT_MESSAGE = "Email error"
    error_code = ErrorCode.EMAIL_ERROR
    provider = Provider.EMAIL


class EmailSendError(EmailError):
    """Не удалось отправить письмо."""

    DEFAULT_MESSAGE = "Failed to send email"
    error_code = ErrorCode.EMAIL_SEND_ERROR


class EmailFetchError(EmailError):
    """Не удалось получить или распарсить письмо."""

    DEFAULT_MESSAGE = "Failed to fetch email"
    error_code = ErrorCode.EMAIL_FETCH_ERROR


# ===== Webhooks =====
class WebhookValidationError(IntegrationError):
    """Некорректный payload вебхука."""

    DEFAULT_MESSAGE = "Webhook validation failed"
    error_code = ErrorCode.WEBHOOK_VALIDATION_ERROR
    http_status = 422
    provider = Provider.WEBHOOK


class WebhookSecurityError(IntegrationError):
    """Не пройдена проверка подписи/источника вебхука."""

    DEFAULT_MESSAGE = "Webhook signature verification failed"
    error_code = ErrorCode.WEBHOOK_SECURITY_ERROR
    http_status = 403
    provider = Provider.WEBHOOK


class ExternalServiceError(IntegrationError):
    """Ошибка внешнего сервиса (API, CRM, сайт)."""

    DEFAULT_MESSAGE = "External service error"
    error_code = ErrorCode.EXTERNAL_SERVICE_ERROR
