"""
Исключения сущностей предметной области.

Базовые ошибки уровня сущностей: не найдено, конфликт, некорректное
состояние. Используются сервисами и репозиториями.
"""

from __future__ import annotations

from typing import Any

from .base import BaseAppException
from .enums import ErrorCode


class EntityError(BaseAppException):
    """Базовое исключение для ошибок сущностей."""

    DEFAULT_MESSAGE = "Entity error"
    error_code = ErrorCode.ENTITY_ERROR
    http_status = 400


class EntityNotFoundError(EntityError):
    """Сущность не найдена."""

    DEFAULT_MESSAGE = "Entity not found"
    error_code = ErrorCode.ENTITY_NOT_FOUND_ERROR
    http_status = 404

    def __init__(
        self,
        entity_name: str | None = None,
        entity_id: Any | None = None,
        message: str | None = None,
        details: Any | None = None,
        status_code: int | None = None,
    ) -> None:
        self.entity_name = entity_name
        self.entity_id = entity_id
        super().__init__(
            error_code=ErrorCode.ENTITY_NOT_FOUND_ERROR,
            message=message
            or f"{entity_name or 'Entity'} with id '{entity_id}' not found",
            details=details or {"entity": entity_name, "id": str(entity_id)},
            status_code=status_code,
        )


class EntityConflictError(EntityError):
    """Конфликт состояния сущности (например, дубликат)."""

    DEFAULT_MESSAGE = "Entity conflict"
    error_code = ErrorCode.CONFLICT_ERROR
    http_status = 409


class EntityValidationError(EntityError):
    """Некорректные данные сущности."""

    DEFAULT_MESSAGE = "Entity validation failed"
    error_code = ErrorCode.VALIDATION_ERROR
    http_status = 422


class UserEntityError(EntityError):
    """Ошибка работы с сущностью пользователя."""

    DEFAULT_MESSAGE = "User entity error"
    error_code = ErrorCode.USER_ENTITY_ERROR


class UserNotFoundError(EntityNotFoundError):
    """Пользователь не найден."""

    DEFAULT_MESSAGE = "User not found"
    error_code = ErrorCode.USER_NOT_FOUND_ERROR
