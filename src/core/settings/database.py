"""
Настройки подключения к инфраструктуре: PostgreSQL, Redis, RabbitMQ.

Каждая секция читает переменные окружения со своим префиксом
(``POSTGRES_``, ``REDIS_``, ``RABBIT_``) и предоставляет DSN/URL
для соответствующего клиента.
"""

from __future__ import annotations

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from core.exceptions.settings import InvalidSettingsValueError
from core.settings.utils import DatabaseURL, validate_positive_int


# ===== Константы =====
PASS_MIN_LENGTH = 8
DEFAULT_POOL_SIZE = 20
DEFAULT_MAX_OVERFLOW = 10

DEFAULT_POSTGRES_HOST = "db"
DEFAULT_POSTGRES_PORT = 5432
DEFAULT_POSTGRES_USER = "data_bridge"
DEFAULT_POSTGRES_PASSWORD = "data_bridge"  # noqa: S105
DEFAULT_POSTGRES_DB = "data_bridge"

DEFAULT_REDIS_HOST = "redis"
DEFAULT_REDIS_PORT = 6379
DEFAULT_REDIS_DB = 0
DEFAULT_REDIS_SOCKET_TIMEOUT = 5.0

DEFAULT_RABBIT_HOST = "rabbitmq"
DEFAULT_RABBIT_PORT = 5672
DEFAULT_RABBIT_USER = "data_bridge"
DEFAULT_RABBIT_VHOST = "/"
DEFAULT_RABBIT_EXCHANGE = "data_bridge"
DEFAULT_RABBIT_QUEUE = "data_bridge.events"
DEFAULT_RABBIT_ROUTING_KEY = "events"


# ===== PostgreSQL =====
class DatabaseSettings(BaseSettings):
    """Настройки подключения к PostgreSQL (asyncpg)."""

    host: str = Field(default=DEFAULT_POSTGRES_HOST, description="Database host")
    port: int = Field(default=DEFAULT_POSTGRES_PORT, description="Database port")
    user: str = Field(default=DEFAULT_POSTGRES_USER, description="Database user")
    password: str = Field(
        default=DEFAULT_POSTGRES_PASSWORD,
        description="Database password",
    )
    db: str = Field(default=DEFAULT_POSTGRES_DB, description="Database name")
    echo: bool = Field(default=False, description="Echo SQL queries")
    pool_size: int = Field(
        default=DEFAULT_POOL_SIZE,
        ge=1,
        le=100,
        description="Connection pool size",
    )
    max_overflow: int = Field(
        default=DEFAULT_MAX_OVERFLOW,
        ge=0,
        description="Maximum overflow connections",
    )
    pool_timeout: float = Field(
        default=30.0,
        gt=0,
        description="Seconds to wait for a connection from the pool",
    )
    pool_recycle: int = Field(
        default=1800,
        ge=0,
        description="Recycle connections after N seconds",
    )

    model_config = SettingsConfigDict(
        env_prefix="POSTGRES_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        case_sensitive=False,
    )

    @field_validator("port")
    @classmethod
    def validate_port(cls, v: int) -> int:
        """Проверяет, что порт положительный."""
        return validate_positive_int("port", v)

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        """Проверяет минимальную длину пароля."""
        if len(v) < PASS_MIN_LENGTH:
            raise InvalidSettingsValueError(
                field_name="password",
                value="***",
                reason=f"Password must be at least {PASS_MIN_LENGTH} characters long",
            )
        return v

    @property
    def dsn(self) -> str:
        """DSN для SQLAlchemy (asyncpg)."""
        return DatabaseURL.build(
            driver="postgresql+asyncpg",
            user=self.user,
            password=self.password,
            host=self.host,
            port=self.port,
            database=self.db,
        )

    @property
    def is_configured(self) -> bool:
        """True, если заданы все обязательные параметры подключения."""
        return bool(self.host and self.user and self.password and self.db)


# ===== Redis =====
class RedisSettings(BaseSettings):
    """Настройки подключения к Redis."""

    host: str = Field(default=DEFAULT_REDIS_HOST, description="Redis host")
    port: int = Field(default=DEFAULT_REDIS_PORT, description="Redis port")
    password: str = Field(default="", description="Redis password (optional)")
    db: int = Field(default=DEFAULT_REDIS_DB, description="Redis database number")
    socket_timeout: float = Field(
        default=DEFAULT_REDIS_SOCKET_TIMEOUT,
        gt=0,
        description="Socket timeout in seconds",
    )
    max_connections: int = Field(
        default=20,
        ge=1,
        description="Maximum connections in the pool",
    )

    model_config = SettingsConfigDict(
        env_prefix="REDIS_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        case_sensitive=False,
    )

    @field_validator("port")
    @classmethod
    def validate_port(cls, v: int) -> int:
        """Проверяет, что порт положительный."""
        return validate_positive_int("port", v)

    @field_validator("db")
    @classmethod
    def validate_db(cls, v: int) -> int:
        """Проверяет, что номер БД неотрицательный."""
        if v < 0:
            raise InvalidSettingsValueError(
                field_name="db",
                value=v,
                reason="Database number must be non-negative",
            )
        return v

    @property
    def url(self) -> str:
        """Redis URL в формате ``redis://[:password@]host:port/db``."""
        auth = f":{self.password}@" if self.password else ""
        return f"redis://{auth}{self.host}:{self.port}/{self.db}"

    @property
    def is_configured(self) -> bool:
        """True, если хост задан."""
        return bool(self.host)


# ===== RabbitMQ =====
class RabbitSettings(BaseSettings):
    """Настройки подключения к RabbitMQ (AMQP) и топологии обмена."""

    enabled: bool = Field(default=True, description="Enable RabbitMQ integration")
    host: str = Field(default=DEFAULT_RABBIT_HOST, description="RabbitMQ host")
    port: int = Field(default=DEFAULT_RABBIT_PORT, description="AMQP port")
    user: str = Field(default=DEFAULT_RABBIT_USER, description="RabbitMQ username")
    password: str = Field(default="", description="RabbitMQ password")
    vhost: str = Field(default=DEFAULT_RABBIT_VHOST, description="Virtual host")
    exchange: str = Field(
        default=DEFAULT_RABBIT_EXCHANGE,
        description="Topic exchange name",
    )
    queue: str = Field(
        default=DEFAULT_RABBIT_QUEUE,
        description="Queue name for integration events",
    )
    routing_key: str = Field(
        default=DEFAULT_RABBIT_ROUTING_KEY,
        description="Default routing key",
    )
    connect_timeout: float = Field(
        default=10.0,
        gt=0,
        description="Connection timeout in seconds",
    )

    model_config = SettingsConfigDict(
        env_prefix="RABBIT_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        case_sensitive=False,
    )

    @field_validator("port")
    @classmethod
    def validate_port(cls, v: int) -> int:
        """Проверяет, что порт положительный."""
        return validate_positive_int("port", v)

    @field_validator("vhost")
    @classmethod
    def validate_vhost(cls, v: str) -> str:
        """Проверяет, что virtual host не пустой."""
        if not v:
            raise InvalidSettingsValueError(
                field_name="vhost",
                value=v,
                reason="Virtual host cannot be empty",
            )
        return v

    @property
    def url(self) -> str:
        """AMQP URL для подключения к брокеру."""
        auth = ""
        if self.user:
            auth = self.user
            if self.password:
                auth += f":{self.password}"
            auth += "@"
        vhost = self.vhost if self.vhost.startswith("/") else f"/{self.vhost}"
        return f"amqp://{auth}{self.host}:{self.port}{vhost}"

    @property
    def is_configured(self) -> bool:
        """True, если заданы хост и пользователь."""
        return bool(self.host and self.user)
