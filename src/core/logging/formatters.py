"""
Форматтеры логов.

- ``SeqClefFormatter`` — событие Seq (``/api/events/raw``): обязательные
  ``Timestamp``/``MessageTemplate``/``Level``, исключение и ``Properties``.
- ``UtcJsonFormatter`` — JSON в stdout/файл с ISO 8601 и UTC.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any

from pythonjsonlogger.json import JsonFormatter

from core.settings.utils import FILTER_FIELDS, SYSTEM_FIELDS

from .redaction import is_safe_log_key, redact_key_value, redact_log_value


JSON_LOG_FORMAT = (
    "%(asctime)s %(levelname)s %(name)s %(module_name)s %(class_name)s "
    "%(method_name)s %(message)s"
)
_TIME_FORMAT_MS = "%Y-%m-%dT%H:%M:%S.%f"


def escape_message_template(message: str) -> str:
    """Экранирует фигурные скобки, чтобы Seq не принял их за плейсхолдеры."""
    return message.replace("{", "{{").replace("}", "}}")


class SeqClefFormatter(logging.Formatter):
    """
    Форматтер событий Seq для endpoint ``/api/events/raw``.

    Документация: https://docs.datalust.co/docs/posting-raw-events
    """

    def __init__(self) -> None:
        super().__init__(datefmt=_TIME_FORMAT_MS)

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:
        """Возвращает время события в ISO 8601 с миллисекундами (UTC)."""
        dt = datetime.fromtimestamp(record.created, tz=UTC)
        return dt.strftime(datefmt or _TIME_FORMAT_MS)[:-3] + "Z"

    def format(self, record: logging.LogRecord) -> str:
        """Форматирует запись в JSON-событие с защитой от падений."""
        try:
            return self._format_impl(record)
        except Exception as e:  # noqa: BLE001 - fallback не должен ронять emit
            return json.dumps(
                {
                    "Timestamp": self.formatTime(record),
                    "MessageTemplate": escape_message_template(str(record.msg)),
                    "Level": "ERROR",
                    "Properties": {
                        "RenderingError": str(e),
                        "OriginalMessage": str(record.msg),
                    },
                },
                ensure_ascii=False,
            )

    def _format_impl(self, record: logging.LogRecord) -> str:
        """Реальная логика форматирования."""
        event: dict[str, Any] = {
            "Timestamp": self.formatTime(record),
            "MessageTemplate": escape_message_template(record.getMessage()),
            "Level": record.levelname,
        }

        if record.exc_info:
            event["Exception"] = self.formatException(record.exc_info)

        properties: dict[str, Any] = {
            "Logger": record.name,
            "ProcessId": record.process,
            "ThreadId": record.thread,
            "FileName": record.filename,
            "LineNumber": record.lineno,
            "Function": record.funcName,
        }

        for attr, dest in FILTER_FIELDS:
            val = getattr(record, attr, None)
            if val:
                properties[dest] = val

        for key, value in record.__dict__.items():
            if key in properties or key in SYSTEM_FIELDS:
                continue
            if isinstance(value, str | int | float | bool | type(None)):
                if isinstance(value, str) and not is_safe_log_key(key):
                    properties[key] = redact_key_value(key, value)
                else:
                    properties[key] = value
                continue
            redacted = redact_log_value(key, value)
            try:
                properties[key] = json.dumps(redacted, default=str, ensure_ascii=False)
            except TypeError, ValueError:
                properties[key] = str(redacted)

        if properties:
            event["Properties"] = properties

        return json.dumps(event, ensure_ascii=False)


class UtcJsonFormatter(JsonFormatter):
    """JSON-форматтер с ``asctime`` в ISO 8601 и явной зоной UTC."""

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:
        """Возвращает время записи вида ``2026-05-11T17:06:48+00:00``."""
        return datetime.fromtimestamp(record.created, tz=UTC).isoformat(
            timespec="seconds"
        )


def create_json_formatter() -> UtcJsonFormatter:
    """Создаёт единый JSON-форматтер для консоли, файла и uvicorn."""
    return UtcJsonFormatter(
        JSON_LOG_FORMAT,
        json_ensure_ascii=False,
        reserved_attrs=sorted(SYSTEM_FIELDS),
    )
