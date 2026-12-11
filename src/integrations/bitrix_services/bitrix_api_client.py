"""
Клиент REST API Bitrix24.

Инкапсулирует:
- подстановку access_token в каждый вызов;
- прозрачное обновление токена при ``expired_token``/``invalid_token``;
- повторы при ограничении частоты запросов (``QUERY_LIMIT_EXCEEDED``,
  HTTP 429/503) с экспоненциальной задержкой;
- проверку наличия поля ``result`` в ответе.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from core.exceptions.bitrix24 import BitrixApiError, BitrixAuthError
from core.logger import logger

from .bitrix_http_client import DEFAULT_TIMEOUT, BitrixHTTPClient


if TYPE_CHECKING:
    from .bitrix_oauth_client import BitrixOAuthClient


# ===== Константы =====
MAX_RETRIES = 2
RATE_LIMIT_RETRIES = 3
RATE_LIMIT_BASE_DELAY = 1.0
RATE_LIMIT_MAX_DELAY = 15.0
REST_API_BASE = "/rest/"
TOKEN_ERROR_CODES = frozenset({"expired_token", "invalid_token"})
RATE_LIMIT_ERROR_CODES = frozenset(
    {"QUERY_LIMIT_EXCEEDED", "OPERATION_TIME_LIMIT", "OVERLOAD_LIMIT"}
)
RATE_LIMIT_STATUSES = frozenset({429, 503})


class BitrixAPIClient(BitrixHTTPClient):
    """
    Клиент для работы с REST API Bitrix24.

    Обеспечивает вызов API-методов с автоматическим обновлением токена
    и повторными попытками при ошибках аутентификации и лимитах.
    """

    def __init__(
        self,
        oauth_client: BitrixOAuthClient,
        api_base_url: str = "",
        max_retries: int = MAX_RETRIES,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        """
        Args:
            oauth_client: OAuth-клиент для управления токенами.
            api_base_url: Базовый URL API (по умолчанию ``{portal}/rest/``).
            max_retries: Количество повторов при ошибках токена.
            timeout: Таймаут HTTP-запросов.
        """
        super().__init__(timeout)
        self.oauth_client = oauth_client
        self.api_base_url = (
            api_base_url or f"{oauth_client.portal_domain}{REST_API_BASE}"
        )
        self.max_retries = max_retries

    # ----- Публичные методы -----

    async def call_api(
        self, method: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """
        Выполняет вызов REST API Bitrix24.

        Args:
            method: Название метода (например, ``crm.deal.list``).
            params: Параметры запроса (объединяются с токеном).

        Returns:
            Ответ API (содержит поле ``result``).

        Raises:
            BitrixAuthError: При ошибке аутентификации после всех попыток.
            BitrixApiError: При ошибке API или неверном формате ответа.
        """
        url = f"{self.api_base_url.rstrip('/')}/{method}"
        rate_limit_attempt = 0

        for attempt in range(self.max_retries + 1):
            try:
                access_token = await self.oauth_client.get_valid_token()
                payload: dict[str, Any] = {"auth": access_token}
                if params:
                    payload.update(params)
                response = await self.post(url, payload)
                if "error" in response and not response.get("result"):
                    if await self._is_rate_limited(response):
                        rate_limit_attempt += 1
                        if rate_limit_attempt > RATE_LIMIT_RETRIES:
                            raise BitrixApiError(  # noqa: TRY301
                                status_code=429,
                                error=str(response.get("error", "unknown_error")),
                                error_description="Rate limit retries exhausted",
                                message="Bitrix24 rate limit exceeded",
                                details={"method": method},
                            )
                        await self._backoff(rate_limit_attempt)
                        continue
                    await self._handle_api_error(response, attempt)
                    continue
                self._ensure_result_in_response(response, method)
            except BitrixAuthError as e:
                logger.warning(
                    "Bitrix24 authentication error on attempt %d/%d: %s",
                    attempt + 1,
                    self.max_retries + 1,
                    e,
                    extra={"bitrix_method": method, "provider": "bitrix24"},
                )
                if attempt >= self.max_retries:
                    logger.error(
                        "Max token refresh retries exceeded",
                        extra={"bitrix_method": method, "provider": "bitrix24"},
                    )
                    raise
                continue
            except BitrixApiError:
                raise
            else:
                return response

        logger.error(
            "Token refresh failed after retries",
            extra={"bitrix_method": method, "provider": "bitrix24"},
        )
        raise BitrixAuthError(message="Token refresh failed after retries")

    # ----- Приватные методы -----

    @staticmethod
    async def _is_rate_limited(response: dict[str, Any]) -> bool:
        """True, если ответ означает превышение лимита запросов."""
        error_code = str(response.get("error", ""))
        status_code = response.get("status_code")
        return error_code in RATE_LIMIT_ERROR_CODES or status_code in (
            RATE_LIMIT_STATUSES
        )

    @staticmethod
    async def _backoff(attempt: int) -> None:
        """Ждёт перед повтором после превышения лимита."""
        delay = min(RATE_LIMIT_BASE_DELAY * 2 ** (attempt - 1), RATE_LIMIT_MAX_DELAY)
        logger.warning(
            "Bitrix24 rate limit hit, retrying in %.1fs",
            delay,
            extra={"provider": "bitrix24"},
        )
        await asyncio.sleep(delay)

    async def _handle_api_error(self, response: dict[str, Any], attempt: int) -> None:
        """
        Обрабатывает ошибку, возвращённую API Bitrix24.

        Args:
            response: Ответ API, содержащий поле ``error``.
            attempt: Номер текущей попытки (с нуля).

        Raises:
            BitrixAuthError: Если ошибка связана с токеном (повтор возможен).
            BitrixApiError: Для всех остальных ошибок API.
        """
        error_code = str(response.get("error", "unknown_error"))
        error_desc = str(response.get("error_description", "Unknown Bitrix API error"))
        status_code = int(response.get("status_code", 400) or 400)

        if error_code in TOKEN_ERROR_CODES:
            logger.warning(
                "Bitrix24 token error '%s', invalidating token (attempt %d/%d)",
                error_code,
                attempt + 1,
                self.max_retries + 1,
                extra={"provider": "bitrix24"},
            )
            await self._invalidate_current_token()
            raise BitrixAuthError(
                error=error_code,
                error_description=error_desc,
                message="Token invalid or expired",
                status_code=status_code,
            )

        logger.error(
            "Bitrix24 API error",
            extra={
                "bitrix_error": error_code,
                "bitrix_error_description": error_desc,
                "http_status": status_code,
                "provider": "bitrix24",
            },
        )
        raise BitrixApiError(
            status_code=status_code,
            error=error_code,
            error_description=error_desc,
        )

    async def _invalidate_current_token(self) -> None:
        """Удаляет текущий access_token из хранилища."""
        try:
            await self.oauth_client.token_storage.delete_token("access_token")
            logger.debug("Access token invalidated successfully")
        except Exception as e:  # noqa: BLE001 - инвалидация не должна ломать вызов
            logger.warning("Failed to invalidate access token: %s", e)

    def _ensure_result_in_response(
        self,
        response: dict[str, Any],
        method: str,
    ) -> None:
        """Проверяет наличие поля ``result`` в ответе API."""
        if "result" in response:
            return
        logger.error(
            "Bitrix24 response missing 'result' field",
            extra={
                "bitrix_method": method,
                "response_keys": sorted(response.keys()),
                "provider": "bitrix24",
            },
        )
        raise BitrixApiError(
            status_code=400,
            message="Response has no 'result' field.",
        )
