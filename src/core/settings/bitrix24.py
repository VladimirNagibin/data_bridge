"""
Настройки интеграции с Bitrix24.

Содержит конфигурацию OAuth-приложения, вебхуков и бизнес-правил.
Все сообщения об ошибках на английском, комментарии и docstrings на русском.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import Field, HttpUrl, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from core.exceptions.settings import InvalidSettingsValueError


if TYPE_CHECKING:
    from pydantic import ValidationInfo


# ===== Константы =====
DEFAULT_PORTAL_URL = "https://example.bitrix24.ru"
DEFAULT_WEBHOOK_MAX_AGE_SECONDS = 300  # 5 минут
DEFAULT_SERVICE_USER_ID = 1
DEFAULT_PROVIDER = "B24"
DEFAULT_CURRENCY = "RUB"
DEFAULT_SERVER_ZONE = "Asia/Novosibirsk"
DEFAULT_OAUTH_SCOPE = "crm,imopenlines,tasks,user"
DEFAULT_REDIRECT_PATH = "/api/v1/bitrix24/auth/callback"

DEAL_WEBHOOK_EVENTS = {
    "ONCRMDEALUPDATE",
    "ONCRMDEALADD",
    "ONCRMDEALDELETE",
}
PRODUCT_WEBHOOK_EVENTS = {
    "ONCRMPRODUCTUPDATE",
    "ONCRMPRODUCTADD",
    "ONCRMPRODUCTDELETE",
}


class Bitrix24Settings(BaseSettings):
    """
    Настройки интеграции с Bitrix24.

    Загружаются из переменных окружения с префиксом ``BITRIX_``.
    Поддерживает OAuth-авторизацию и входящие вебхуки.
    """

    # ----- OAuth -----
    client_id: str = Field(default="", description="OAuth client ID")
    client_secret: str = Field(default="", description="OAuth client secret")
    portal_url: HttpUrl | str = Field(
        default=DEFAULT_PORTAL_URL,
        description="Bitrix24 portal URL (must use HTTPS)",
    )
    redirect_uri: HttpUrl | str = Field(
        default="http://localhost:8080" + DEFAULT_REDIRECT_PATH,
        description="OAuth redirect URI registered in the Bitrix24 app",
    )
    scope: str = Field(
        default=DEFAULT_OAUTH_SCOPE,
        description="OAuth scopes requested by the application",
    )

    # ----- Бизнес-правила -----
    currency: str = Field(default=DEFAULT_CURRENCY, description="Default currency")
    server_zone_info: str = Field(
        default=DEFAULT_SERVER_ZONE,
        description="Timezone used to interpret Bitrix24 datetimes",
    )
    service_user_id: int = Field(
        default=DEFAULT_SERVICE_USER_ID,
        ge=1,
        description="Bitrix24 user ID for service operations",
    )
    system_user_id: int = Field(
        default=DEFAULT_SERVICE_USER_ID,
        ge=1,
        description="Bitrix24 system user ID used in audit fields",
    )
    default_provider: str = Field(
        default=DEFAULT_PROVIDER,
        description="Provider tag used in token storage keys",
    )

    # ----- Вебхуки -----
    webhook_key: str = Field(default="", description="Webhook key (URL part)")
    webhook_token: str = Field(
        default="",
        description="Default incoming webhook token",
    )
    webhook_max_age_seconds: int = Field(
        default=DEFAULT_WEBHOOK_MAX_AGE_SECONDS,
        ge=1,
        description="Maximum age of a webhook request in seconds",
    )
    webhook_tokens: dict[str, str] = Field(
        default_factory=dict,
        description="Entity-specific webhook tokens",
    )

    # ----- Отладка -----
    test_mode: bool = Field(
        default=False,
        description="Enable test mode (bypass some validations)",
    )

    model_config = SettingsConfigDict(
        env_prefix="BITRIX_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        extra="ignore",
        case_sensitive=False,
    )

    # ----- Валидаторы -----
    @field_validator("portal_url", "redirect_uri", mode="before")
    @classmethod
    def ensure_https_or_localhost(cls, v: Any, info: ValidationInfo) -> Any:
        """
        Проверяет, что URL использует HTTPS.

        Исключение — localhost/127.0.0.1: локальная разработка допускает HTTP.

        Args:
            v: Значение URL.
            info: Информация о поле.

        Returns:
            Проверенное значение.

        Raises:
            InvalidSettingsValueError: Если протокол не HTTPS и это не localhost.
        """
        if v is None:
            return None
        str_v = str(v)
        if str_v.startswith(("https://", "HTTPS://")):
            return v
        if str_v.startswith(("http://localhost", "http://127.0.0.1")):
            return v
        raise InvalidSettingsValueError(
            field_name=str(info.field_name),
            value=v,
            reason=f"{info.field_name} must use HTTPS protocol",
        )

    # ----- Прокси-свойства -----
    @property
    def is_configured(self) -> bool:
        """True, если OAuth-приложение настроено."""
        return bool(self.client_id and self.client_secret and self.portal_url)

    @property
    def portal_domain(self) -> str:
        """Домен портала без протокола и завершающего слеша."""
        domain = str(self.portal_url)
        if domain.startswith(("https://", "http://")):
            domain = domain.split("://", 1)[1]
        return domain.rstrip("/")

    @property
    def has_webhook_credentials(self) -> bool:
        """True, если заданы ключ и токен вебхука."""
        return bool(self.webhook_key and self.webhook_token)

    # ----- Вебхуки -----
    def get_webhook_config(self, token: str, events: set[str]) -> dict[str, Any]:
        """
        Возвращает конфигурацию проверки вебхука.

        Args:
            token: Ожидаемый токен.
            events: Разрешённые события.

        Returns:
            Словарь для валидатора вебхука.
        """
        return {
            "expected_tokens": {token: self.portal_domain},
            "allowed_events": list(events),
            "max_age": self.webhook_max_age_seconds,
        }

    def _get_entity_token(self, entity_name: str) -> str:
        """Возвращает токен сущности или общий токен вебхука."""
        return self.webhook_tokens.get(entity_name, self.webhook_token)

    @property
    def webhook_deal_config(self) -> dict[str, Any]:
        """Конфигурация вебхука для сделок."""
        return self.get_webhook_config(
            self._get_entity_token("deal"),
            DEAL_WEBHOOK_EVENTS,
        )

    @property
    def webhook_product_config(self) -> dict[str, Any]:
        """Конфигурация вебхука для товаров."""
        return self.get_webhook_config(
            self._get_entity_token("product"),
            PRODUCT_WEBHOOK_EVENTS,
        )
