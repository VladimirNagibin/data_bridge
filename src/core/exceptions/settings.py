"""
Исключения конфигурации приложения.

Иерархия: ``SettingsError`` → конкретные ошибки загрузки и валидации
настроек. Используются в :mod:`core.settings`.
"""

from __future__ import annotations

from typing import Any

from .base import BaseAppException
from .enums import ErrorCode


# ===== Базовое исключение конфигурации =====
class SettingsError(BaseAppException):
    """Базовое исключение для ошибок конфигурации."""

    DEFAULT_MESSAGE = "Configuration error"
    error_code = ErrorCode.SETTINGS_ERROR
    http_status = 500


# ===== Некорректное значение параметра =====
class InvalidSettingsValueError(SettingsError):
    """
    Исключение при некорректном значении параметра настроек.

    Хранит ``field_name``, ``value`` и ``reason`` — они попадают в лог и в
    ответ API, что упрощает диагностику мисконфигурации при деплое.
    """

    DEFAULT_MESSAGE = "Invalid settings value"
    error_code = ErrorCode.INVALID_SETTINGS_VALUE_ERROR

    def __init__(
        self,
        field_name: str,
        value: Any,
        reason: str,
        message: str | None = None,
        details: Any | None = None,
        status_code: int | None = None,
    ) -> None:
        self.field_name = field_name
        self.value = value
        self.reason = reason
        super().__init__(
            error_code=ErrorCode.INVALID_SETTINGS_VALUE_ERROR,
            message=(message or f"Invalid value for '{field_name}': {value}. {reason}"),
            details=details
            or {"field": field_name, "value": str(value), "reason": reason},
            status_code=status_code,
        )


# ===== Загрузка настроек =====
class SettingsLoadError(SettingsError):
    """Исключение при ошибке загрузки настроек из окружения."""

    DEFAULT_MESSAGE = "Failed to load settings"
    error_code = ErrorCode.SETTINGS_LOAD_ERROR


# ===== Валидация production-окружения =====
class ProductionSettingsError(SettingsError):
    """Исключение при ошибке валидации настроек для production."""

    DEFAULT_MESSAGE = "Production settings validation failed"
    error_code = ErrorCode.PRODUCTION_SETTINGS_ERROR
