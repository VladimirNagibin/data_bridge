"""
Фильтры и безопасный Logger.

- ``SafeExtraLogger`` — не падает на ``extra`` с ключами, зарезервированными
  :class:`logging.LogRecord` (например ``filename``), и определяет
  ``class_name``/``method_name`` по ``co_qualname`` вызывающего кадра
  без дорогого ``inspect.stack()``.
- ``CallerInfoFilter`` — добавляет в запись контекст выполнения
  (модуль, класс, метод), идентификаторы корреляции, имя сервиса и
  окружение, маскирует секреты.
"""

from __future__ import annotations

import io
import logging
import os
import sys
import traceback
from typing import TYPE_CHECKING, Any

from core.settings.utils import LOG_RECORD_ATTRS, SYSTEM_FIELDS

from .context import (
    get_class_name,
    get_job_name,
    get_request_id,
    get_run_id,
)
from .redaction import (
    is_safe_log_key,
    redact_key_value,
    redact_log_value,
    redact_text,
)


if TYPE_CHECKING:
    from collections.abc import Mapping
    from types import FrameType


_LOGGING_SOURCE_FILE = os.path.normcase(logging.addLevelName.__code__.co_filename)
_RESERVED_LOG_EXTRA_KEYS: frozenset[str] = LOG_RECORD_ATTRS


def sanitize_log_extra(
    extra: Mapping[str, object] | None,
) -> dict[str, object] | None:
    """Убирает ключи extra, конфликтующие с полями LogRecord."""
    if extra is None:
        return None
    cleaned: dict[str, object] = {}
    for key, value in extra.items():
        if key not in _RESERVED_LOG_EXTRA_KEYS:
            cleaned[key] = value
            continue
        alias = "file_name" if key == "filename" else f"extra_{key}"
        cleaned.setdefault(alias, value)
    return cleaned


def _is_internal_frame(frame: FrameType) -> bool:
    """True для кадров модуля logging и механизма импорта (как в stdlib)."""
    filename = os.path.normcase(frame.f_code.co_filename)
    return filename == _LOGGING_SOURCE_FILE or (
        "importlib" in filename and "_bootstrap" in filename
    )


def split_qualname(qualname: str) -> tuple[str | None, str]:
    """
    Делит ``co_qualname`` на имя класса и имя функции.

    Args:
        qualname: Например ``PriceLoader.run`` или ``helper``.

    Returns:
        Кортеж (класс или ``None``, функция): ``("PriceLoader", "run")``.
        Для вложенных функций (``f.<locals>.inner``) класс — ``None``.
    """
    parts = qualname.split(".")
    owner = parts[-2] if len(parts) > 1 else None
    if owner == "<locals>":
        owner = None
    return owner, parts[-1]


class SafeExtraLogger(logging.Logger):
    """
    Logger, устойчивый к ``extra`` с зарезервированными ключами.

    Дополнительно записывает в ``funcName`` квалифицированное имя
    (``Class.method``) — из него фильтр получает class_name и method_name.
    """

    def makeRecord(
        self,
        name: str,
        level: int,
        fn: str,
        lno: int,
        msg: object,
        args: Any,
        exc_info: Any,
        func: str | None = None,
        extra: Mapping[str, object] | None = None,
        sinfo: str | None = None,
    ) -> logging.LogRecord:
        return super().makeRecord(
            name,
            level,
            fn,
            lno,
            msg,
            args,
            exc_info,
            func=func,
            extra=sanitize_log_extra(extra),
            sinfo=sinfo,
        )

    def findCaller(
        self,
        stack_info: bool = False,
        stacklevel: int = 1,
    ) -> tuple[str, int, str, str | None]:
        """
        Находит кадр вызывающего кода, как stdlib, но возвращает
        ``co_qualname`` вместо ``co_name``.
        """
        frame = sys._getframe(0)
        while stacklevel > 0:
            next_frame = frame.f_back
            if next_frame is None:
                break
            frame = next_frame
            if not _is_internal_frame(frame):
                stacklevel -= 1

        stack_text: str | None = None
        if stack_info:
            with io.StringIO() as buffer:
                buffer.write("Stack (most recent call last):\n")
                traceback.print_stack(frame, file=buffer)
                stack_text = buffer.getvalue().rstrip("\n")

        code = frame.f_code
        return code.co_filename, frame.f_lineno or 0, code.co_qualname, stack_text


# До первого getLogger: extra {"filename": ...} иначе роняет emit.
logging.setLoggerClass(SafeExtraLogger)


class CallerInfoFilter(logging.Filter):
    """
    Добавляет в запись контекст выполнения и маскирует секреты.

    Фильтр вешается на каждый хендлер: фильтры логгера не применяются
    к записям дочерних логгеров, пришедшим через ``propagate``. Повторный
    проход по той же записи (несколько хендлеров) идемпотентен.
    """

    def __init__(
        self,
        service_name: str | None = None,
        environment: str | None = None,
    ) -> None:
        """
        Args:
            service_name: Имя сервиса (поле ``service`` в каждой записи).
            environment: Окружение (поле ``environment``).
        """
        super().__init__()
        self._service_name = service_name
        self._environment = environment

    def filter(self, record: logging.LogRecord) -> bool:
        """Обогащает и маскирует запись; всегда пропускает её дальше."""
        self._add_caller_info(record)
        self._add_correlation_ids(record)
        self._add_service_info(record)
        self._redact_extra(record)
        self._redact_message(record)
        return True

    # ----- Приватные методы -----
    def _add_caller_info(self, record: logging.LogRecord) -> None:
        """Заполняет module_name, class_name, method_name."""
        if not getattr(record, "module_name", None):
            record.module_name = record.pathname or None
        owner, function_name = split_qualname(record.funcName or "")
        if not getattr(record, "method_name", None):
            record.method_name = function_name or None
        if not getattr(record, "class_name", None):
            record.class_name = owner or get_class_name()

    def _add_correlation_ids(self, record: logging.LogRecord) -> None:
        """Добавляет request_id, correlation_id, run_id и job_name."""
        request_id = getattr(record, "request_id", None) or get_request_id()
        if request_id:
            record.request_id = request_id
            if not getattr(record, "correlation_id", None):
                record.correlation_id = request_id

        run_id = getattr(record, "run_id", None) or get_run_id()
        if run_id:
            record.run_id = run_id

        job_name = getattr(record, "job_name", None) or get_job_name()
        if job_name:
            record.job_name = job_name

    def _add_service_info(self, record: logging.LogRecord) -> None:
        """Добавляет имя сервиса и окружение."""
        if self._service_name and not getattr(record, "service", None):
            record.service = self._service_name
        if self._environment and not getattr(record, "environment", None):
            record.environment = self._environment

    def _redact_extra(self, record: logging.LogRecord) -> None:
        """Маскирует секреты в полях extra."""
        for key, value in list(record.__dict__.items()):
            if key in SYSTEM_FIELDS:
                continue
            if is_safe_log_key(key) and isinstance(value, str):
                continue
            if isinstance(value, str):
                setattr(record, key, redact_key_value(key, value))
            elif isinstance(value, dict | list | tuple):
                setattr(record, key, redact_log_value(key, value))

    def _redact_message(self, record: logging.LogRecord) -> None:
        """
        Маскирует секреты в итоговом тексте сообщения (после подстановки
        args), чтобы токены из аргументов ``%s`` тоже не утекали.
        """
        if not isinstance(record.msg, str):
            return
        try:
            message = record.getMessage()
        except TypeError, ValueError:
            record.msg = redact_text(record.msg)
            return
        redacted = redact_text(message)
        if redacted != message:
            record.msg = redacted
            record.args = None
