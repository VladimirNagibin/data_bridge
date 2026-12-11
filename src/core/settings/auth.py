"""
Настройки внутренней аутентификации и авторизации.

Содержит конфигурацию JWT, учётной записи администратора и параметров
безопасности. Используется административным API и защищёнными эндпоинтами.
"""

from __future__ import annotations

from datetime import timedelta

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from core.exceptions.settings import InvalidSettingsValueError


# ===== Константы =====
SECRET_KEY_MIN_LENGTH = 32
ADMIN_PASS_MIN_LENGTH = 8
DEFAULT_ACCESS_TOKEN_EXPIRE_MINUTES = 60
DEFAULT_REFRESH_TOKEN_EXPIRE_DAYS = 30


class AuthSettings(BaseSettings):
    """
    Настройки аутентификации и авторизации.

    Загружаются из переменных окружения с префиксом ``AUTH_``.
    """

    secret_key: SecretStr = Field(
        default=SecretStr("change-me-32-char-min-secret-key!!!"),
        description="JWT secret key (min 32 chars for production)",
    )
    algorithm: str = Field(default="HS256", description="JWT signing algorithm")
    access_token_expire_minutes: int = Field(
        default=DEFAULT_ACCESS_TOKEN_EXPIRE_MINUTES,
        description="Access token lifetime in minutes",
    )
    refresh_token_expire_days: int = Field(
        default=DEFAULT_REFRESH_TOKEN_EXPIRE_DAYS,
        description="Refresh token lifetime in days",
    )
    admin_username: str = Field(
        default="admin",
        description="Default admin username",
    )
    admin_password: SecretStr | None = Field(
        default=None,
        description="Default admin password (development only)",
    )

    model_config = SettingsConfigDict(
        env_prefix="AUTH_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        case_sensitive=False,
    )

    @field_validator("secret_key")
    @classmethod
    def validate_secret_key(cls, v: str | SecretStr) -> SecretStr:
        """Проверяет минимальную длину секретного ключа."""
        value = v.get_secret_value() if isinstance(v, SecretStr) else v
        if len(value) < SECRET_KEY_MIN_LENGTH:
            raise InvalidSettingsValueError(
                field_name="secret_key",
                value="***",
                reason=(
                    f"Secret key must be at least {SECRET_KEY_MIN_LENGTH} "
                    "characters long"
                ),
            )
        return v if isinstance(v, SecretStr) else SecretStr(v)

    @field_validator("admin_password")
    @classmethod
    def validate_admin_password(cls, v: str | SecretStr | None) -> SecretStr | None:
        """Проверяет минимальную длину пароля администратора."""
        if v is None:
            return None
        value = v.get_secret_value() if isinstance(v, SecretStr) else v
        if len(value) < ADMIN_PASS_MIN_LENGTH:
            raise InvalidSettingsValueError(
                field_name="admin_password",
                value="***",
                reason=(
                    f"Admin password must be at least {ADMIN_PASS_MIN_LENGTH} "
                    "characters long"
                ),
            )
        return v if isinstance(v, SecretStr) else SecretStr(v)

    @property
    def access_token_expires(self) -> timedelta:
        """Время жизни access токена."""
        return timedelta(minutes=self.access_token_expire_minutes)

    @property
    def refresh_token_expires(self) -> timedelta:
        """Время жизни refresh токена."""
        return timedelta(days=self.refresh_token_expire_days)
