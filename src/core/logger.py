"""
Точка входа в логирование приложения.

Модуль импортируется первым (в ``main.py``), поэтому логирование готово
до создания FastAPI-приложения и до запуска uvicorn::

    from core.logger import logger

    logger.info("Service started", extra={"version": "0.1.0"})
"""

from __future__ import annotations

import logging
from typing import Any

from core.exceptions.base import BaseAppException
from core.logging.config import configure_logging, get_logger


# Инициализация при импорте: APP_*/SEQ_* применяются сразу.
configure_logging()

#: Основной логгер сервиса.
logger: logging.Logger = get_logger()


def log_exception(
    exc: BaseException,
    *,
    message: str = "Operation failed",
    level: int = logging.ERROR,
    extra: dict[str, Any] | None = None,
    exc_info: bool = True,
) -> None:
    """
    Логирует исключение со структурированными полями.

    Для :class:`BaseAppException` добавляет ``error_code``, ``status_code``
    и ``details`` — их видно в Seq без парсинга текста.

    Args:
        exc: Исключение.
        message: Сообщение лога.
        level: Уровень логирования.
        extra: Дополнительные поля; объединяются со служебными.
        exc_info: Добавлять traceback (для ожидаемых доменных ошибок
            обычно не нужен).
    """
    fields: dict[str, Any] = {
        "error_type": type(exc).__name__,
        "error": str(exc),
    }
    if isinstance(exc, BaseAppException):
        fields["error_code"] = exc.error_code
        fields["status_code"] = exc.status_code
        fields["details"] = exc.details
    if extra:
        fields.update(extra)
    logger.log(level, message, extra=fields, exc_info=exc_info)


__all__ = ["configure_logging", "get_logger", "log_exception", "logger"]
