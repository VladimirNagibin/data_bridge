"""
Утилиты модуля настроек.

Содержит перечисление уровней логирования, построитель DSN и константы,
описывающие поля :class:`logging.LogRecord` (используются форматтерами
и фильтрами логов).
Все сообщения об ошибках на английском, комментарии и docstrings на русском.
"""

from __future__ import annotations

import logging
from enum import StrEnum
from typing import Any

from core.exceptions.settings import InvalidSettingsValueError


# ===== Перечисление уровней логирования =====
class LogLevel(StrEnum):
    """Допустимые уровни логирования в приложении."""

    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


# ===== Построитель URL подключения =====
class DatabaseURL:
    """Утилитарный класс для формирования DSN строки подключения к БД."""

    @staticmethod
    def build(
        driver: str,
        user: str,
        password: str,
        host: str,
        port: int,
        database: str,
        **kwargs: Any,
    ) -> str:
        """
        Строит DSN строку подключения к базе данных.

        Args:
            driver: Драйвер БД (например, ``postgresql+asyncpg``).
            user: Имя пользователя.
            password: Пароль.
            host: Хост БД.
            port: Порт.
            database: Имя базы данных.
            **kwargs: Дополнительные параметры подключения (query string).

        Returns:
            Сформированная DSN строка.
        """
        query_params = "&".join(f"{k}={v}" for k, v in kwargs.items())
        query = f"?{query_params}" if query_params else ""
        return f"{driver}://{user}:{password}@{host}:{port}/{database}{query}"


# ===== Валидаторы =====
def validate_positive_int(field_name: str, value: int) -> int:
    """
    Проверяет, что целое число положительное (``> 0``).

    Args:
        field_name: Имя поля (для сообщения об ошибке).
        value: Проверяемое значение.

    Returns:
        Проверенное значение без изменений.

    Raises:
        InvalidSettingsValueError: Если значение меньше или равно нулю.
    """
    if value <= 0:
        raise InvalidSettingsValueError(
            field_name=field_name,
            value=value,
            reason="Value must be positive",
        )
    return value


# ===== Константы для логирования =====
# Атрибуты стандартного LogRecord текущей версии Python и поля,
# которые Formatter добавляет при форматировании.
LOG_RECORD_ATTRS: frozenset[str] = frozenset(
    logging.LogRecord(
        name="",
        level=logging.INFO,
        pathname="",
        lineno=0,
        msg="",
        args=(),
        exc_info=None,
    ).__dict__
) | {"asctime", "message"}

# Поля записи лога, которые не следует включать в пользовательские свойства
# (``color_message`` — дубль сообщения с ANSI-кодами от uvicorn).
SYSTEM_FIELDS: frozenset[str] = LOG_RECORD_ATTRS | {
    "module_name",
    "class_name",
    "method_name",
    "source_line",
    "color_message",
}

# Маппинг кастомных атрибутов записи в имена свойств Seq.
FILTER_FIELDS: list[tuple[str, str]] = [
    ("module_name", "SourceModule"),
    ("class_name", "SourceClass"),
    ("method_name", "SourceMethod"),
    ("source_line", "SourceLine"),
]
