"""
Исключения при работе со схемами данных (Pydantic DTO).

Используются в :mod:`schemas.base_schemas` и :mod:`schemas.data_mapping`.
"""

from __future__ import annotations

from typing import Any

from .base import BaseAppException
from .enums import ErrorCode


class SchemaError(BaseAppException):
    """Базовое исключение для ошибок при работе со схемой данных."""

    DEFAULT_MESSAGE = "Schema error"
    error_code = ErrorCode.SCHEMA_ERROR
    http_status = 422


class ComparisonError(SchemaError):
    """Ошибка сравнения сущностей."""

    DEFAULT_MESSAGE = "Comparison schemas error"
    error_code = ErrorCode.COMPARISON_ERROR


class FieldComparisonError(ComparisonError):
    """Ошибка сравнения конкретного поля."""

    DEFAULT_MESSAGE = "Field comparison error"
    error_code = ErrorCode.FIELD_COMPARISON_ERROR

    def __init__(
        self,
        field_name: str,
        reason: str,
        message: str | None = None,
        details: Any | None = None,
        status_code: int | None = None,
    ) -> None:
        self.field_name = field_name
        self.reason = reason
        super().__init__(
            error_code=ErrorCode.FIELD_COMPARISON_ERROR,
            message=message or f"Invalid comparison for '{field_name}': {reason}",
            details=details,
            status_code=status_code,
        )


class PaginationError(SchemaError):
    """Ошибка при работе с пагинацией."""

    DEFAULT_MESSAGE = "Pagination error"
    error_code = ErrorCode.PAGINATION_ERROR


class SchemaValidationError(SchemaError):
    """Ошибка валидации схемы."""

    DEFAULT_MESSAGE = "Schema validation error"
    error_code = ErrorCode.SCHEMA_VALIDATION_ERROR


class NegativeValueError(SchemaValidationError):
    """Неотрицательное поле получило отрицательное значение."""

    DEFAULT_MESSAGE = "Negative value error"
    error_code = ErrorCode.NEGATIVE_VALUE_ERROR
