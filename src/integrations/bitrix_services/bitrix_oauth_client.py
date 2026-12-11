"""
OAuth-клиент Bitrix24.

Отвечает за:
- генерацию URL авторизации;
- обмен authorization code на access/refresh токены;
- обновление access токена по refresh токену;
- хранение токенов в Redis (через :class:`TokenStorage`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode

from core import get_settings
from core.exceptions.bitrix24 import BitrixApiError, BitrixAuthError
from core.logger import logger

from .bitrix_http_client import DEFAULT_TIMEOUT, BitrixHTTPClient


if TYPE_CHECKING:
    from services.token_services.token_storage import TokenStorage


# ===== Константы =====
OAUTH_ENDPOINT = "/oauth/authorize/"
TOKEN_ENDPOINT = "/oauth/token/"  # noqa: S105
DEFAULT_TTL_ACCESS_TOKEN = 3600
DEFAULT_TTL_REFRESH_TOKEN = 15_552_000  # 180 дней


class BitrixOAuthClient(BitrixHTTPClient):
    """
    OAuth-клиент для авторизации и управления токенами Bitrix24.

    Наследует HTTP-транспорт и добавляет специфическую логику OAuth.
    """

    def __init__(
        self,
        token_storage: TokenStorage,
        portal_domain: str | None = None,
        client_id: str | None = None,
        client_secret: str | None = None,
        redirect_uri: str | None = None,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        """
        Args:
            token_storage: Хранилище токенов.
            portal_domain: Базовый URL портала (по умолчанию из настроек).
            client_id: ID приложения Bitrix24.
            client_secret: Секрет приложения.
            redirect_uri: URI редиректа после авторизации.
            timeout: Таймаут HTTP-запросов.
        """
        super().__init__(timeout)
        settings = get_settings().bitrix24
        self.portal_domain = (
            portal_domain.rstrip("/")
            if portal_domain
            else str(settings.portal_url).rstrip("/")
        )
        self.client_id = client_id or settings.client_id
        self.client_secret = client_secret or settings.client_secret
        self.redirect_uri = redirect_uri or str(settings.redirect_uri or "")
        self.scope = settings.scope
        self.token_url = f"{self.portal_domain}{TOKEN_ENDPOINT}"
        self.token_storage = token_storage

    # ----- Публичные методы -----

    async def get_valid_token(self) -> str:
        """
        Возвращает действующий access_token.

        Сначала читает токен из хранилища; если его нет — обновляет по
        refresh_token; если нет и refresh — требует переавторизацию.

        Returns:
            Действующий access_token.

        Raises:
            BitrixAuthError: Если токенов нет или обновление не удалось.
        """
        if access_token := await self.token_storage.get_token("access_token"):
            return access_token

        if refresh_token := await self.token_storage.get_token("refresh_token"):
            logger.info("Access token expired, refreshing via refresh_token")
            return await self._refresh_access_token(refresh_token)

        logger.warning("No valid tokens available, re-authentication required")
        auth_url = self.get_auth_url()
        raise BitrixAuthError(
            error="AUTHENTICATION_REQUIRED",
            message="No valid tokens available",
            error_description=f"Please re-authorize at: {auth_url}",
            details={"auth_url": auth_url},
        )

    async def fetch_token(self, auth_code: str) -> str:
        """
        Обменивает authorization code на пару токенов.

        Args:
            auth_code: Код, полученный после авторизации пользователя.

        Returns:
            Полученный access_token.

        Raises:
            BitrixAuthError: Если код недействителен.
            BitrixApiError: При сетевых проблемах.
        """
        form_data: dict[str, Any] = {
            "grant_type": "authorization_code",
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "redirect_uri": self.redirect_uri,
            "code": auth_code,
        }
        return await self._exchange_token(form_data, "authorization")

    def get_auth_url(self) -> str:
        """Генерирует URL авторизации пользователя в Bitrix24."""
        params: dict[str, Any] = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
        }
        if self.scope:
            params["scope"] = self.scope
        return f"{self.portal_domain}{OAUTH_ENDPOINT}?{urlencode(params)}"

    # ----- Приватные методы -----

    async def _refresh_access_token(self, refresh_token: str) -> str:
        """
        Обновляет access_token по refresh_token.

        Raises:
            BitrixAuthError: Если refresh_token недействителен.
            BitrixApiError: При проблемах сети.
        """
        form_data = {
            "grant_type": "refresh_token",
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "refresh_token": refresh_token,
        }
        return await self._exchange_token(form_data, "refresh")

    async def _exchange_token(self, form_data: dict[str, Any], operation: str) -> str:
        """
        Запрашивает токены у портала и сохраняет их.

        Args:
            form_data: Параметры запроса (grant_type, client_id и т.д.).
            operation: Название операции для логов.

        Returns:
            Полученный access_token.

        Raises:
            BitrixAuthError: Если портал вернул ошибку OAuth.
            BitrixApiError: При ошибках запроса или парсинга.
        """
        token_data = await self.get(self.token_url, params=form_data)
        self._validate_token_response(token_data)
        access_token = self._extract_access_token(token_data)
        await self._save_tokens(token_data)
        logger.info(
            "Bitrix24 token exchange successful",
            extra={
                "grant_type": form_data["grant_type"],
                "operation": operation,
                "provider": "bitrix24",
            },
        )
        return access_token

    def _validate_token_response(self, token_data: dict[str, Any]) -> None:
        """
        Проверяет ответ токенного эндпоинта на наличие ошибки.

        Raises:
            BitrixAuthError: Если в ответе есть поле ``error``.
        """
        if "error" not in token_data:
            return
        error_code = str(token_data.get("error", "OAUTH_TOKEN_ERROR"))
        error_msg = str(token_data.get("error_description", "Unknown OAuth error"))
        logger.error(
            "Bitrix24 OAuth error",
            extra={
                "oauth_error": error_code,
                "oauth_error_description": error_msg,
                "provider": "bitrix24",
            },
        )
        raise BitrixAuthError(
            error=error_code,
            error_description=error_msg,
            message="OAuth token exchange failed",
            details={"auth_url": self.get_auth_url()},
        )

    def _extract_access_token(self, token_data: dict[str, Any]) -> str:
        """
        Извлекает access_token из ответа.

        Raises:
            BitrixAuthError: Если поле отсутствует или не является строкой.
        """
        access_token = token_data.get("access_token")
        if not isinstance(access_token, str) or not access_token:
            logger.error(
                "Invalid access_token in Bitrix24 response: %s",
                type(access_token).__name__,
                extra={"provider": "bitrix24"},
            )
            raise BitrixAuthError(
                error_description="Missing or invalid access_token in response",
                message="Invalid token response format",
                details={"auth_url": self.get_auth_url()},
            )
        return access_token

    async def _save_tokens(self, token_data: dict[str, Any]) -> None:
        """
        Сохраняет access_token и refresh_token в хранилище.

        Raises:
            BitrixAuthError: Если в ответе нет обязательных полей.
            BitrixApiError: Если сохранить токены не удалось.
        """
        try:
            expires_in = int(token_data.get("expires_in", DEFAULT_TTL_ACCESS_TOKEN))
            await self.token_storage.save_token(
                str(token_data["access_token"]),
                "access_token",
                expire_seconds=expires_in,
            )
            await self.token_storage.save_token(
                str(token_data["refresh_token"]),
                "refresh_token",
                expire_seconds=DEFAULT_TTL_REFRESH_TOKEN,
            )
        except KeyError as e:
            logger.error(
                "Missing field in Bitrix24 token response: %s",
                e,
                extra={"provider": "bitrix24"},
            )
            raise BitrixAuthError(
                error_description=f"Token response missing field: {e}",
                message="Incomplete token data",
                details={"auth_url": self.get_auth_url()},
            ) from e
        except Exception as e:
            logger.exception("Failed to save Bitrix24 tokens")
            raise BitrixApiError(
                status_code=500,
                message="Token storage failure",
                details={"error": str(e)},
            ) from e
        logger.debug("Bitrix24 tokens saved to storage")
