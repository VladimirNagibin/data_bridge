"""
Базовые настройки приложения и логирования Seq.

Содержит конфигурацию приложения (хост, порт, уровень логирования,
директории, CORS) и настройки отправки логов в Seq.
Все сообщения об ошибках на английском, комментарии и docstrings на русском.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from core.exceptions.settings import InvalidSettingsValueError
from core.settings.utils import LogLevel


# ===== Константы =====
DEFAULT_LOGGING_FILE_MAX_BYTES = 50_000_000  # 50 MB
DEFAULT_LOGGING_BACKUP_COUNT = 5
DEFAULT_HOST = "0.0.0.0"  # noqa: S104 - контейнер слушает все интерфейсы
DEFAULT_PORT = 8000
SEQ_DEFAULT_URL = "http://seq:80"
SRC_DIR = Path(__file__).resolve().parents[2]


# ===== Основной класс настроек приложения =====
class AppSettings(BaseSettings):
    """
    Основные настройки FastAPI приложения.

    Загружаются из переменных окружения с префиксом ``APP_``.
    """

    # ----- Поля модели -----
    project_name: str = Field(
        default="data_bridge",
        description="Project name (used in docs and logs)",
    )
    service_name: str = Field(
        default="data_bridge",
        description="Service name added to every log record",
    )
    host: str = Field(
        default=DEFAULT_HOST,
        description="Server bind host",
    )
    port: int = Field(
        default=DEFAULT_PORT,
        ge=1,
        le=65535,
        description="Server port (1-65535)",
    )
    reload: bool = Field(
        default=False,
        description="Enable auto-reload (development only)",
    )
    log_level: LogLevel = Field(
        default=LogLevel.INFO,
        description="Logging level",
    )
    base_dir: Path = Field(
        default=SRC_DIR,
        description="Base directory of the application sources",
    )
    api_prefix: str = Field(
        default="/api",
        description="Prefix for API routes",
    )
    docs_url: str = Field(
        default="/api/openapi",
        description="Swagger UI path",
    )
    openapi_url: str = Field(
        default="/api/openapi.json",
        description="OpenAPI schema path",
    )
    cors_origins: list[str] = Field(
        default_factory=list,
        description="Allowed CORS origins (empty = CORS disabled)",
    )

    # ----- Файловое логирование -----
    log_to_file: bool = Field(
        default=False,
        description="Enable file logging (stdout is the primary sink)",
    )
    logging_file_max_bytes: int = Field(
        default=DEFAULT_LOGGING_FILE_MAX_BYTES,
        gt=0,
        description="Maximum size of a log file in bytes",
    )
    logging_backup_count: int = Field(
        default=DEFAULT_LOGGING_BACKUP_COUNT,
        ge=0,
        description="Number of backup log files to keep",
    )

    model_config = SettingsConfigDict(
        env_prefix="APP_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        case_sensitive=False,
    )

    # ----- Валидаторы -----
    @field_validator("base_dir", mode="after")
    @classmethod
    def validate_base_dir(cls, v: Path) -> Path:
        """
        Проверяет, что базовая директория существует и является директорией.

        Args:
            v: Путь к базовой директории.

        Returns:
            Проверенный путь.

        Raises:
            InvalidSettingsValueError: Если директория не существует.
        """
        if not v.exists():
            raise InvalidSettingsValueError(
                field_name="base_dir",
                value=str(v),
                reason="Directory does not exist",
            )
        if not v.is_dir():
            raise InvalidSettingsValueError(
                field_name="base_dir",
                value=str(v),
                reason="Path is not a directory",
            )
        return v

    @field_validator("log_level", mode="before")
    @classmethod
    def validate_log_level(cls, v: Any) -> LogLevel:
        """
        Преобразует строку в :class:`LogLevel`.

        Args:
            v: Значение уровня логирования.

        Returns:
            LogLevel.

        Raises:
            InvalidSettingsValueError: Если уровень неизвестен.
        """
        if isinstance(v, LogLevel):
            return v
        if isinstance(v, str):
            try:
                return LogLevel(v.upper())
            except ValueError as e:
                raise InvalidSettingsValueError(
                    field_name="log_level",
                    value=v,
                    reason=f"Invalid log level: {e}",
                ) from e
        raise InvalidSettingsValueError(
            field_name="log_level",
            value=v,
            reason=f"Expected LogLevel or string, got {type(v).__name__}",
        )

    # ----- Прокси-свойства -----
    @property
    def is_dev(self) -> bool:
        """True, если приложение запущено в режиме разработки."""
        return self.reload or self.log_level == LogLevel.DEBUG

    # ----- Вспомогательные методы -----
    def get_log_file_path(self) -> Path:
        """Возвращает путь к файлу лога, создавая директорию при необходимости."""
        log_dir = self.base_dir / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        return log_dir / "app.log"


# ===== Настройки Seq =====
class SeqSettings(BaseSettings):
    """
    Настройки отправки логов в Seq через HTTP API.

    Загружаются из переменных окружения с префиксом ``SEQ_``.
    """

    enabled: bool = Field(
        default=True,
        description="Enable Seq logging",
    )
    url: str = Field(
        default=SEQ_DEFAULT_URL,
        description="Seq server URL",
    )
    api_key: str = Field(
        default="",
        description="API key for Seq authentication",
    )
    level: str = Field(
        default=LogLevel.DEBUG,
        description="Minimum log level to send to Seq",
    )
    environment: str = Field(
        default="development",
        description="Environment name (development, staging, production)",
    )

    model_config = SettingsConfigDict(
        env_prefix="SEQ_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        case_sensitive=False,
    )

    # ----- Валидаторы -----
    @field_validator("url", mode="before")
    @classmethod
    def validate_url(cls, v: Any) -> str:
        """Проверяет, что URL Seq задан и имеет корректный протокол."""
        if not isinstance(v, str):
            raise InvalidSettingsValueError(
                field_name="url",
                value=str(v),
                reason="URL must be a string",
            )
        v = v.strip()
        if not v:
            raise InvalidSettingsValueError(
                field_name="url",
                value=v,
                reason="URL cannot be empty",
            )
        if not v.startswith(("http://", "https://")):
            raise InvalidSettingsValueError(
                field_name="url",
                value=v,
                reason="URL must start with http:// or https://",
            )
        return str(v)

    @field_validator("level")
    @classmethod
    def validate_level(cls, v: str) -> str:
        """Проверяет, что уровень логирования допустим."""
        valid_levels = {item.value for item in LogLevel}
        v_upper = v.upper()
        if v_upper not in valid_levels:
            raise InvalidSettingsValueError(
                field_name="level",
                value=v,
                reason=f"Invalid log level. Allowed: {', '.join(valid_levels)}",
            )
        return v_upper

    # ----- Прокси-свойства -----
    @property
    def is_enabled(self) -> bool:
        """True, если отправка в Seq включена и URL задан."""
        return self.enabled and bool(self.url.strip())
