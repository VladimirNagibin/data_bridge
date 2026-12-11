"""
Пакет логирования: контекст, форматтеры, хендлеры, конфигурация.

Публичный вход — :func:`configure_logging` и :func:`get_logger`.
Обычно импортируют :mod:`core.logger`, который уже инициализирует
логирование при импорте.
"""

from __future__ import annotations

from .config import configure_logging, get_logger, get_logging_settings
from .context import (
    bind_class,
    bind_log_context,
    get_job_name,
    get_request_id,
    get_run_id,
    log_run,
    new_id,
    reset_log_context,
)
from .filters import CallerInfoFilter, SafeExtraLogger, split_qualname
from .formatters import (
    SeqClefFormatter,
    UtcJsonFormatter,
    create_json_formatter,
)
from .handlers import SeqJsonHandler
from .redaction import redact_key_value, redact_log_value, redact_text, redact_url


__all__ = [
    "CallerInfoFilter",
    "SafeExtraLogger",
    "SeqClefFormatter",
    "SeqJsonHandler",
    "UtcJsonFormatter",
    "bind_class",
    "bind_log_context",
    "configure_logging",
    "create_json_formatter",
    "get_job_name",
    "get_logger",
    "get_logging_settings",
    "get_request_id",
    "get_run_id",
    "log_run",
    "new_id",
    "redact_key_value",
    "redact_log_value",
    "redact_text",
    "redact_url",
    "reset_log_context",
    "split_qualname",
]
