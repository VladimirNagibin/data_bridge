"""
Ядро приложения: агрегированные настройки и общие утилиты.

Модуль предоставляет ленивый синглтон ``settings`` — он создаётся при
первом обращении, поэтому импорт ``core`` не требует валидного окружения
(важно для настройки логирования и для тестов).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from core.exceptions.settings import (
    InvalidSettingsValueError,
    ProductionSettingsError,
    SettingsLoadError,
)
from core.settings import (
    AppSettings,
    AuthSettings,
    Bitrix24Settings,
    DatabaseSettings,
    EmailSettings,
    LogLevel,
    RabbitSettings,
    RedisSettings,
    SeqSettings,
    TelegramSettings,
    WhatsAppSettings,
)


# ===== Константы =====
ENCRYPTION_KEY_MIN_LENGTH = 44  # Длина ключа Fernet в base64
DEFAULT_MAX_FILE_SIZE = 20 * 1024 * 1024  # 20 МБ
PROJECT_ROOT = Path(__file__).resolve().parent.parent

_logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    """
    Главный класс настроек приложения.

    Загружает конфигурацию из переменных окружения и файла ``.env``,
    агрегирует секции и проверяет production-инварианты.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        case_sensitive=False,
    )

    # ----- Секции -----
    app: AppSettings = Field(default_factory=AppSettings)
    seq: SeqSettings = Field(default_factory=SeqSettings)
    database: DatabaseSettings = Field(default_factory=DatabaseSettings)
    redis: RedisSettings = Field(default_factory=RedisSettings)
    rabbitmq: RabbitSettings = Field(default_factory=RabbitSettings)
    auth: AuthSettings = Field(default_factory=AuthSettings)
    bitrix24: Bitrix24Settings = Field(default_factory=Bitrix24Settings)
    telegram: TelegramSettings = Field(default_factory=TelegramSettings)
    whatsapp: WhatsAppSettings = Field(default_factory=WhatsAppSettings)
    email: EmailSettings = Field(default_factory=EmailSettings)

    # ----- Глобальные настройки -----
    encryption_key: str = Field(
        default="",
        description="Fernet key used to encrypt stored tokens",
    )
    max_file_size: int = Field(
        default=DEFAULT_MAX_FILE_SIZE,
        gt=0,
        description="Maximum size of an uploaded file in bytes",
    )

    # ----- Валидаторы -----
    @field_validator("encryption_key")
    @classmethod
    def validate_encryption_key(cls, v: str) -> str:
        """
        Проверяет, что ключ шифрования является валидным Fernet-ключом.

        Args:
            v: Значение ключа.

        Returns:
            Проверенный ключ.

        Raises:
            InvalidSettingsValueError: Если ключ пустой или неверного формата.
        """
        if not v:
            raise InvalidSettingsValueError(
                field_name="encryption_key",
                value="",
                reason="ENCRYPTION_KEY must be set (generate: fernet key)",
            )
        if len(v) < ENCRYPTION_KEY_MIN_LENGTH:
            raise InvalidSettingsValueError(
                field_name="encryption_key",
                value="***",
                reason=(
                    "Encryption key must be at least "
                    f"{ENCRYPTION_KEY_MIN_LENGTH} characters long"
                ),
            )
        try:
            Fernet(v.encode())
        except (ValueError, TypeError) as e:
            raise InvalidSettingsValueError(
                field_name="encryption_key",
                value="***",
                reason=f"Invalid Fernet key: {e}",
            ) from e
        return v

    @model_validator(mode="after")
    def check_production_on_load(self) -> Settings:
        """Проверяет production-инварианты, если приложение не в dev-режиме."""
        if not self.is_dev:
            errors = self._collect_production_errors()
            if errors:
                _logger.error("Production settings validation failed: %s", errors)
                raise ProductionSettingsError(message=", ".join(errors))
        return self

    # ----- Прокси-свойства -----
    @property
    def dsn(self) -> str:
        """DSN для подключения к БД."""
        return self.database.dsn

    @property
    def is_dev(self) -> bool:
        """True, если приложение запущено в development-режиме."""
        return self.app.is_dev

    @property
    def bitrix_configured(self) -> bool:
        """True, если OAuth-приложение Bitrix24 настроено."""
        return self.bitrix24.is_configured

    # ----- Production-валидация -----
    def _collect_production_errors(self) -> list[str]:
        """Собирает список нарушений production-конфигурации."""
        errors: list[str] = []
        if self.app.reload:
            errors.append("APP_RELOAD must be False in production")
        if self.app.log_level == LogLevel.DEBUG:
            errors.append("APP_LOG_LEVEL must not be DEBUG in production")
        if self.app.log_to_file:
            errors.append("APP_LOG_TO_FILE must be False in production (use Seq)")
        if len(self.auth.secret_key.get_secret_value()) < 32:
            errors.append("AUTH_SECRET_KEY is missing or too short (min 32 chars)")
        if not self.encryption_key:
            errors.append("ENCRYPTION_KEY is missing")
        return errors

    def validate_production(self) -> None:
        """
        Выполняет полную валидацию настроек для production.

        Raises:
            ProductionSettingsError: Если найдены ошибки.
        """
        errors = self._collect_production_errors()
        if errors:
            _logger.error("Production validation failed: %s", errors)
            raise ProductionSettingsError(message=", ".join(errors))
        _logger.info("Production settings are valid")


# ===== Ленивый синглтон =====
_settings_instance: Settings | None = None


def _load_settings() -> Settings:
    """
    Загружает настройки приложения.

    Returns:
        Экземпляр настроек.

    Raises:
        SettingsLoadError: Если загрузка или валидация не удались.
    """
    try:
        instance = Settings()
        _logger.debug("Settings loaded successfully")
    except SettingsLoadError:
        raise
    except Exception as e:
        _logger.critical("Failed to load settings: %s", e, exc_info=True)
        raise SettingsLoadError(message=f"Could not initialize settings: {e}") from e
    return instance


def get_settings() -> Settings:
    """Возвращает синглтон настроек (создаёт при первом вызове)."""
    global _settings_instance
    if _settings_instance is None:
        _settings_instance = _load_settings()
    return _settings_instance


def reset_settings_cache() -> None:
    """Сбрасывает кеш настроек (используется в тестах)."""
    global _settings_instance
    _settings_instance = None


def __getattr__(name: str) -> Any:
    """Ленивая загрузка ``settings``: логирование не поднимает все настройки."""
    if name == "settings":
        return get_settings()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "PROJECT_ROOT",
    "Settings",
    "get_settings",
    "reset_settings_cache",
    "settings",
]
