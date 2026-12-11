"""
Инициализация логирования приложения.

Единая точка настройки: stdout (JSON), опциональный файл с ротацией и Seq.
Вызывается из :mod:`core.logger` при импорте — до первого ``get_logger``,
чтобы uvicorn и приложение использовали одну конфигурацию.
"""

from __future__ import annotations

import atexit
import logging
import logging.config
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from core.settings.base import AppSettings, SeqSettings

from .filters import CallerInfoFilter
from .formatters import create_json_formatter
from .handlers import SeqJsonHandler


# ===== Константы =====
FILE_MAX_BYTES = 10 * 1024 * 1024
FILE_BACKUP_COUNT = 5

_init_done = False
_app_settings: AppSettings | None = None
_seq_settings: SeqSettings | None = None


def _build_logging_config(
    log_level: str,
    *,
    service_name: str | None = None,
    environment: str | None = None,
) -> dict[str, Any]:
    """Собирает dictConfig с уровнем и фильтром контекста."""
    level = str(log_level)
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "filters": {
            "caller_info": {
                "()": CallerInfoFilter,
                "service_name": service_name,
                "environment": environment,
            },
        },
        "formatters": {
            "json": {"()": create_json_formatter},
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "formatter": "json",
                "filters": ["caller_info"],
                "stream": "ext://sys.stdout",
            },
        },
        "loggers": {
            "": {
                "handlers": ["console"],
                "level": level,
                "propagate": False,
            },
            # Ошибки uvicorn идут в root: консоль, файл и Seq.
            "uvicorn": {"level": level, "handlers": [], "propagate": True},
            "uvicorn.error": {"level": level, "handlers": [], "propagate": True},
            # Access-лог приложения пишет middleware; access uvicorn отключён.
            "uvicorn.access": {"level": "WARNING", "handlers": [], "propagate": False},
            "httpx": {"level": "WARNING"},
            "httpcore": {"level": "WARNING"},
            "asyncio": {"level": "WARNING"},
        },
    }


def _create_file_handler(app_settings: AppSettings) -> RotatingFileHandler | None:
    """Создаёт файловый хендлер с ротацией. Возвращает ``None`` при ошибке."""
    try:
        log_dir = Path(app_settings.base_dir) / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            log_dir / "log.json",
            maxBytes=app_settings.logging_file_max_bytes,
            backupCount=app_settings.logging_backup_count,
            encoding="utf-8",
        )
        handler.setFormatter(create_json_formatter())
        handler.setLevel(app_settings.log_level)
    except (OSError, ValueError) as e:
        logging.getLogger(__name__).error(
            "Failed to create file handler: %s", e, exc_info=True
        )
        return None
    return handler


def _create_seq_handler(seq_settings: SeqSettings) -> SeqJsonHandler | None:
    """Создаёт хендлер Seq. Возвращает ``None`` при ошибке конфигурации."""
    if not seq_settings.is_enabled:
        return None
    try:
        handler = SeqJsonHandler(
            server_url=seq_settings.url,
            api_key=seq_settings.api_key,
        )
        handler.setFormatter(_seq_formatter())
        handler.setLevel(getattr(logging, seq_settings.level.upper(), logging.INFO))
    except (ValueError, TypeError, OSError) as e:
        logging.getLogger(__name__).error(
            "Seq handler configuration error: %s", e, exc_info=True
        )
        return None
    return handler


def _seq_formatter() -> Any:
    """Импорт форматтера откладывается, чтобы не тянуть лишние зависимости."""
    from .formatters import SeqClefFormatter

    return SeqClefFormatter()


def patch_logging_handlers(
    app_settings: AppSettings,
    seq_settings: SeqSettings,
    *,
    service_name: str | None = None,
) -> None:
    """
    Добавляет файловый и Seq хендлеры к корневому логгеру (без дублирования).

    Каждый хендлер получает собственный :class:`CallerInfoFilter`.
    """
    root = logging.getLogger()
    filter_ = CallerInfoFilter(service_name, seq_settings.environment)
    file_enabled = False
    seq_enabled = False

    if (
        app_settings.log_to_file
        and not any(isinstance(h, RotatingFileHandler) for h in root.handlers)
        and (file_handler := _create_file_handler(app_settings))
    ):
        file_handler.addFilter(filter_)
        root.addHandler(file_handler)
        file_enabled = True

    if (
        seq_settings.is_enabled
        and not any(isinstance(h, SeqJsonHandler) for h in root.handlers)
        and (seq_handler := _create_seq_handler(seq_settings))
    ):
        seq_handler.addFilter(filter_)
        root.addHandler(seq_handler)
        seq_enabled = True

    logger = logging.getLogger(__name__)
    if file_enabled:
        logger.info("File logging enabled: %s", app_settings.get_log_file_path())
    if seq_enabled:
        logger.info("Seq logging enabled: %s", seq_settings.url)
    else:
        logger.info("Seq logging disabled (set SEQ_ENABLED=true and SEQ_URL)")


def _shutdown_logging() -> None:
    """Корректно закрывает хендлеры, включая фоновый Seq-воркер."""
    root = logging.getLogger()
    for handler in list(root.handlers):
        try:
            handler.flush()
            handler.close()
        except ValueError, OSError:
            # Поток уже закрыт интерпретатором — это нормально при выходе.
            continue
        except Exception as e:  # noqa: BLE001 - логирование уже останавливается
            sys.stderr.write(f"Failed to close log handler {handler!r}: {e!r}\n")
    logging.shutdown()


def configure_logging(
    *,
    service_name: str | None = None,
    force: bool = False,
) -> None:
    """
    Инициализирует логирование из переменных окружения ``APP_*``/``SEQ_*``.

    Идемпотентно: повторные вызовы игнорируются (кроме ``force=True``).

    Args:
        service_name: Имя сервиса, добавляется полем ``service`` в каждую запись.
        force: Пересоздать конфигурацию (используется в тестах).
    """
    global _init_done, _app_settings, _seq_settings
    if _init_done and not force:
        return

    _app_settings = AppSettings()
    _seq_settings = SeqSettings()
    resolved_service = service_name or _app_settings.service_name

    logging.config.dictConfig(
        _build_logging_config(
            _app_settings.log_level,
            service_name=resolved_service,
            environment=_seq_settings.environment,
        )
    )
    patch_logging_handlers(
        _app_settings,
        _seq_settings,
        service_name=resolved_service,
    )

    logging.getLogger(resolved_service).setLevel(_app_settings.log_level)
    atexit.register(_shutdown_logging)
    _init_done = True


def get_logger(name: str | None = None) -> logging.Logger:
    """
    Возвращает настроенный логгер.

    Args:
        name: Имя логгера; по умолчанию — имя сервиса из настроек.

    Returns:
        Готовый к использованию :class:`logging.Logger`.
    """
    configure_logging()
    if name:
        return logging.getLogger(name)
    return logging.getLogger(_app_settings.service_name if _app_settings else "app")


def get_logging_settings() -> tuple[AppSettings, SeqSettings]:
    """Возвращает настройки, использованные при инициализации логирования."""
    configure_logging()
    if _app_settings is None or _seq_settings is None:
        raise RuntimeError("Logging settings were not initialized")
    return _app_settings, _seq_settings
