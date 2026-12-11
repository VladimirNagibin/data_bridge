"""
Исключения интеграции с Bitrix24.

Иерархия:
- ``Bitrix24Error`` — базовое;
- ``BitrixValidationError`` → ``BitrixParseError``, ``BitrixTypeError``;
- ``BitrixAuthError`` — проблемы OAuth/токенов;
- ``BitrixApiError`` — ошибки REST API.
"""

from __future__ import annotations

from typing import Any

from .base import BaseAppException
from .enums import ErrorCode


# ===== Базовое исключение Bitrix24 =====
class Bitrix24Error(BaseAppException):
    """Базовое исключение для ошибок работы с Bitrix24."""

    DEFAULT_MESSAGE = "Bitrix24 error"
    error_code = ErrorCode.BITRIX24_ERROR
    http_status = 502


# ----- Ошибки обработки полей -----
class BitrixValidationError(Bitrix24Error):
    """Ошибка валидации значения поля Bitrix24."""

    DEFAULT_MESSAGE = "Invalid Bitrix24 field value"
    error_code = ErrorCode.BITRIX_VALIDATION_ERROR
    http_status = 422

    def __init__(
        self,
        field_name: str | None = None,
        value: Any | None = None,
        reason: str | None = None,
        message: str | None = None,
        details: Any | None = None,
        status_code: int | None = None,
    ) -> None:
        self.field_name = field_name
        self.value = value
        self.reason = reason
        super().__init__(
            error_code=self.error_code,
            message=message or f"Invalid value for '{field_name}': {value}. {reason}",
            details=details,
            status_code=status_code,
        )


class BitrixParseError(BitrixValidationError):
    """Не удалось распарсить значение поля Bitrix24."""

    DEFAULT_MESSAGE = "Failed to parse Bitrix24 field value"
    error_code = ErrorCode.BITRIX_PARSE_ERROR


class BitrixTypeError(BitrixValidationError):
    """Тип значения поля Bitrix24 не соответствует ожидаемому."""

    DEFAULT_MESSAGE = "Unexpected Bitrix24 field type"
    error_code = ErrorCode.BITRIX_TYPE_ERROR


# ----- Аутентификация -----
class BitrixAuthError(Bitrix24Error):
    """Ошибка аутентификации в Bitrix24 (OAuth, токены)."""

    DEFAULT_MESSAGE = "Bitrix authentication failed"
    error_code = ErrorCode.BITRIX_AUTH_ERROR
    http_status = 401

    def __init__(
        self,
        error: str = "Unknown error",
        error_description: str = "Unknown Bitrix API error",
        message: str | None = None,
        details: Any | None = None,
        status_code: int | None = None,
    ) -> None:
        self.error = error
        self.error_description = error_description
        super().__init__(
            error_code=ErrorCode.BITRIX_AUTH_ERROR,
            message=message or self.DEFAULT_MESSAGE,
            details=details,
            status_code=status_code,
        )

    def to_dict(self) -> dict[str, Any]:
        """Дополняет ответ API полями OAuth-ошибки."""
        payload = super().to_dict()
        payload["error"] = self.error
        payload["error_description"] = self.error_description
        return payload


# ----- REST API -----
class BitrixApiError(Bitrix24Error):
    """Ошибка при вызове методов REST API Bitrix24."""

    DEFAULT_MESSAGE = "Bitrix api error"
    error_code = ErrorCode.BITRIX_API_ERROR
    http_status = 502

    def __init__(
        self,
        error: str = "Unknown error",
        error_description: str = "Unknown Bitrix API error",
        message: str | None = None,
        details: Any | None = None,
        status_code: int | None = None,
    ) -> None:
        self.error = error
        self.error_description = error_description
        super().__init__(
            error_code=ErrorCode.BITRIX_API_ERROR,
            message=message or self.DEFAULT_MESSAGE,
            details=details,
            status_code=status_code,
        )

    def is_expected_error(self, expected_error: str) -> bool:
        """Проверяет, что описание ошибки совпадает с ожидаемым."""
        return self.error_description == expected_error

    def is_not_found_error(self) -> bool:
        """Проверяет, что ошибка означает «объект не найден»."""
        return self.status_code == 400 and self.is_expected_error("Not found")
