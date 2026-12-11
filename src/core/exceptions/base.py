"""
Базовое исключение приложения.

Все прикладные исключения наследуются от :class:`BaseAppException`.
Каждый класс задаёт:
- ``error_code`` — машиночитаемый код (см. :mod:`core.exceptions.enums`);
- ``DEFAULT_MESSAGE`` — сообщение по умолчанию (на английском);
- ``http_status`` — HTTP-статус, который вернёт API по умолчанию.

Экземпляр дополнительно принимает ``message``, ``details`` (произвольные
структурированные данные для логов и ответа API) и ``status_code``
(переопределение HTTP-статуса).
"""

from __future__ import annotations

from typing import Any

from .enums import ErrorCode


class BaseAppException(Exception):
    """Базовое исключение для всех ошибок приложения."""

    #: Код ошибки по умолчанию для класса.
    error_code: str | ErrorCode = ErrorCode.BASE_ERROR
    #: Человекочитаемое сообщение по умолчанию (на английском).
    DEFAULT_MESSAGE: str = "Application error"
    #: HTTP-статус, возвращаемый API для этого класса ошибок.
    http_status: int = 400

    def __init__(
        self,
        error_code: str | ErrorCode | None = None,
        message: str | None = None,
        details: Any | None = None,
        status_code: int | None = None,
    ) -> None:
        """
        Инициализирует исключение.

        Args:
            error_code: Код ошибки (переопределяет код класса).
            message: Сообщение (переопределяет сообщение класса).
            details: Дополнительные детали для логов и ответа API.
            status_code: HTTP-статус (переопределяет ``http_status``).
        """
        self.error_code = str(error_code if error_code is not None else self.error_code)
        self.message = message or self.DEFAULT_MESSAGE
        self.details = details
        self.status_code = status_code if status_code is not None else self.http_status
        super().__init__(self.message)

    # ----- Представление -----

    def to_dict(self) -> dict[str, Any]:
        """Возвращает словарь для структурированного ответа API и логов."""
        return {
            "error_code": self.error_code,
            "message": self.message,
            "details": self.details,
            "status_code": self.status_code,
        }

    def __repr__(self) -> str:
        return (
            f"<{self.__class__.__name__} code='{self.error_code}' "
            f"message='{self.message}'>"
        )

    def __str__(self) -> str:
        return f"[{self.error_code}] {self.message}"


class DomainError(BaseAppException):
    """Промежуточный класс для доменных ошибок без собственного кода."""

    def __init__(
        self,
        message: str | None = None,
        details: Any | None = None,
        status_code: int | None = None,
    ) -> None:
        super().__init__(
            error_code=None,
            message=message,
            details=details,
            status_code=status_code,
        )
