"""
HTTP-транспорт для Bitrix24.

Единая точка сетевого взаимодействия с порталом: таймауты, заголовок
``X-Request-ID`` для сквозной трассировки, обработка HTTP-ошибок и
нормализация ошибок Bitrix в доменные исключения.

Клиент держит одно keep-alive соединение на экземпляр; закрывается
через :meth:`BitrixHTTPClient.aclose` при остановке DI-контейнера.
"""

from __future__ import annotations

from typing import Any

import httpx

from core.exceptions.bitrix24 import BitrixApiError, BitrixAuthError
from core.logger import logger
from core.logging.context import get_request_id


# ===== Константы и алиасы =====
DEFAULT_TIMEOUT = 10.0
AUTH_ERROR_STATUSES: tuple[int, ...] = (401, 403)
REQUEST_ID_HEADER = "X-Request-ID"
JsonResponse = dict[str, Any]
HTTP_METHODS: tuple[str, ...] = ("GET", "POST")


class BitrixHTTPClient:
    """
    Асинхронный HTTP-клиент для API Bitrix24.

    Обеспечивает GET/POST с обработкой ошибок, валидацией JSON и
    логированием. Может использоваться как контекстный менеджер.
    """

    def __init__(self, timeout: float = DEFAULT_TIMEOUT) -> None:
        """
        Args:
            timeout: Таймаут HTTP-запросов в секундах.
        """
        self.timeout = timeout
        self._client: httpx.AsyncClient | None = None
        self._last_status_code: int = 0

    async def __aenter__(self) -> BitrixHTTPClient:
        """Создаёт HTTP-сессию при входе в контекст."""
        self._get_client()
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        """Закрывает HTTP-сессию при выходе из контекста."""
        await self.aclose()

    async def aclose(self) -> None:
        """Закрывает HTTP-соединение (идемпотентно)."""
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    # ----- Публичные методы -----

    async def get(self, url: str, params: dict[str, Any] | None = None) -> JsonResponse:
        """
        Выполняет GET-запрос.

        Args:
            url: Полный URL запроса.
            params: Query-параметры.

        Returns:
            Ответ сервера в виде JSON-объекта.

        Raises:
            BitrixAuthError: При 401/403.
            BitrixApiError: При прочих HTTP-ошибках, сетевых ошибках и
                некорректном JSON.
        """
        return await self._request("GET", url, params=params)

    async def post(
        self, url: str, payload: dict[str, Any] | None = None
    ) -> JsonResponse:
        """
        Выполняет POST-запрос с JSON-телом.

        Args:
            url: Полный URL запроса.
            payload: Тело запроса.

        Returns:
            Ответ сервера; дополнительно содержит ``status_code``.

        Raises:
            BitrixAuthError: При 401/403.
            BitrixApiError: При прочих ошибках.
        """
        response = await self._request("POST", url, json=payload)
        response["status_code"] = self._last_status_code
        return response

    # ----- Приватные методы ядра -----

    def _get_client(self) -> httpx.AsyncClient:
        """Лениво создаёт переиспользуемый HTTP-клиент."""
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=self.timeout)
        return self._client

    async def _request(
        self,
        method: str,
        url: str,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> JsonResponse:
        """
        Базовый метод выполнения HTTP-запроса.

        Args:
            method: HTTP-метод (GET или POST).
            url: URL запроса.
            params: Query-параметры (GET).
            json: JSON-тело (POST).

        Returns:
            Распарсенный JSON-ответ.

        Raises:
            BitrixAuthError: При ошибке аутентификации.
            BitrixApiError: При любых других ошибках.
        """
        normalized_method = method.upper()
        if normalized_method not in HTTP_METHODS:
            raise BitrixApiError(
                status_code=400,
                error_description=f"Unsupported HTTP method: {method}",
                message=f"Invalid method '{method}' for Bitrix24 API request",
            )

        client = self._get_client()
        headers: dict[str, str] = {}
        if request_id := get_request_id():
            headers[REQUEST_ID_HEADER] = request_id

        try:
            if normalized_method == "GET":
                response = await client.get(url, params=params, headers=headers)
            else:
                response = await client.post(
                    url,
                    json=json,
                    headers={**headers, "Content-Type": "application/json"},
                )

            self._last_status_code = response.status_code
            logger.debug(
                "Bitrix24 HTTP response",
                extra={
                    "http_method": normalized_method,
                    "http_url": url,
                    "http_status": response.status_code,
                    "provider": "bitrix24",
                },
            )
            await self._raise_for_status(response)
            return self._parse_json_response(response)
        except httpx.RequestError as e:
            logger.error(
                "Network error during %s request: %s",
                normalized_method,
                e,
                extra={"http_url": url, "provider": "bitrix24"},
            )
            raise BitrixApiError(
                status_code=503,
                message="Unable to connect to Bitrix24",
                details={"url": url, "error": str(e)},
            ) from e
        except BitrixAuthError, BitrixApiError:
            raise
        except Exception as e:
            logger.exception("Unexpected error in Bitrix24 HTTP client")
            raise BitrixApiError(
                status_code=500,
                message="Internal client error",
                details={"url": url, "error": str(e)},
            ) from e

    async def _raise_for_status(self, response: httpx.Response) -> None:
        """
        Преобразует HTTP-статус ответа в доменное исключение.

        Args:
            response: Ответ httpx.

        Raises:
            BitrixAuthError: При 401/403.
            BitrixApiError: При прочих 4xx/5xx.
        """
        if 200 <= response.status_code < 300:
            return

        error_description, error = self._extract_error_body(response)

        if response.status_code in AUTH_ERROR_STATUSES:
            logger.warning(
                "Bitrix24 authentication error",
                extra={
                    "http_status": response.status_code,
                    "bitrix_error": error,
                    "provider": "bitrix24",
                },
            )
            raise BitrixAuthError(
                error=error,
                error_description=error_description,
                message=f"Authentication failed with status {response.status_code}",
                status_code=response.status_code,
            )

        logger.error(
            "Bitrix24 API error",
            extra={
                "http_status": response.status_code,
                "bitrix_error": error,
                "bitrix_error_description": error_description,
                "provider": "bitrix24",
            },
        )
        raise BitrixApiError(
            error=error,
            error_description=error_description,
            status_code=response.status_code,
            message=f"Bitrix API error: {error_description}",
        )

    @staticmethod
    def _extract_error_body(response: httpx.Response) -> tuple[str, str]:
        """Извлекает ``error_description`` и ``error`` из тела ошибки."""
        try:
            error_body = response.json()
        except ValueError:
            return response.text[:500], "HTTP_STATUS_ERROR"
        if not isinstance(error_body, dict):
            return response.text[:500], "HTTP_STATUS_ERROR"
        return (
            str(error_body.get("error_description", response.text[:500])),
            str(error_body.get("error", "HTTP_STATUS_ERROR")),
        )

    @staticmethod
    def _parse_json_response(response: httpx.Response) -> JsonResponse:
        """
        Парсит ответ в JSON и проверяет, что это объект.

        Raises:
            BitrixApiError: Если ответ не является JSON-объектом.
        """
        try:
            data = response.json()
        except ValueError as e:
            logger.error("Invalid JSON response from Bitrix24: %s", e)
            raise BitrixApiError(
                status_code=502,
                message="Invalid JSON from Bitrix24",
            ) from e

        if not isinstance(data, dict):
            logger.error(
                "Expected JSON object from Bitrix24, got %s",
                type(data).__name__,
            )
            raise BitrixApiError(
                status_code=502,
                message="Response is not a JSON object",
            )
        return data
