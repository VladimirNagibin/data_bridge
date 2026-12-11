"""
Пакет настроек приложения.

Публичный API: :class:`Settings` (агрегат всех секций) и ленивый
синглтон ``settings``.

Секции читают переменные окружения с собственными префиксами:
``APP_``, ``SEQ_``, ``POSTGRES_``, ``REDIS_``, ``RABBIT_``, ``AUTH_``,
``BITRIX_``, ``TELEGRAM_``, ``WHATSAPP_``, ``EMAIL_``.
"""

from __future__ import annotations

from .auth import AuthSettings
from .base import AppSettings, SeqSettings
from .bitrix24 import Bitrix24Settings
from .database import DatabaseSettings, RabbitSettings, RedisSettings
from .integrations import EmailSettings, TelegramSettings, WhatsAppSettings
from .utils import LogLevel


__all__ = [
    "AppSettings",
    "AuthSettings",
    "Bitrix24Settings",
    "DatabaseSettings",
    "EmailSettings",
    "LogLevel",
    "RabbitSettings",
    "RedisSettings",
    "SeqSettings",
    "Settings",
    "TelegramSettings",
    "WhatsAppSettings",
]
