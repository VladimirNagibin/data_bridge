"""Тесты HTTP-слоя: health, обработчики ошибок, заголовки трассировки."""

from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI, Query

from core.exceptions import BitrixAuthError, EntityNotFoundError
from main import app, configure_exception_handlers
from middleware.request_context import RequestContextMiddleware


BASE_URL = "http://testserver"


@pytest.fixture
async def client() -> httpx.AsyncClient:
    """HTTP-клиент поверх ASGI-приложения (lifespan не запускается)."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as http_client:
        yield http_client


@pytest.fixture
async def error_client() -> httpx.AsyncClient:
    """Приложение с обработчиками ошибок и тестовыми маршрутами."""
    test_app = FastAPI()
    configure_exception_handlers(test_app)
    test_app.add_middleware(RequestContextMiddleware)

    @test_app.get("/raise/domain")
    async def raise_domain() -> None:
        raise BitrixAuthError(
            message="Authorization code is required",
            error="AUTHENTICATION_REQUIRED",
        )

    @test_app.get("/raise/not-found")
    async def raise_not_found() -> None:
        raise EntityNotFoundError(entity_name="Deal", entity_id=42)

    @test_app.get("/validate")
    async def validate(limit: int = Query(ge=1)) -> dict[str, int]:
        return {"limit": limit}

    transport = httpx.ASGITransport(app=test_app)
    async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as http_client:
        yield http_client


async def test_liveness(client: httpx.AsyncClient) -> None:
    """Liveness отвечает 200 и JSON-конвертом SuccessResponse."""
    response = await client.get("/api/health/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["success"] is True
    assert payload["data"]["status"] == "healthy"
    assert response.headers["X-Request-ID"]


async def test_request_id_is_propagated(client: httpx.AsyncClient) -> None:
    """Присланный X-Request-ID сохраняется в заголовке и теле ответа."""
    response = await client.get(
        "/api/health/health",
        headers={"X-Request-ID": "trace-123"},
    )
    assert response.headers["X-Request-ID"] == "trace-123"
    assert float(response.headers["X-Execution-Time-Ms"]) >= 0
    payload = response.json()
    assert payload["request_id"] == "trace-123"
    assert isinstance(payload["execution_time"], float)


async def test_not_found_uses_unified_error_shape(
    client: httpx.AsyncClient,
) -> None:
    """404 возвращается в едином формате ErrorResponse."""
    response = await client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    payload = response.json()
    assert payload["success"] is False
    assert payload["error_code"] == "NOT_FOUND_ERROR"
    assert "request_id" in payload


async def test_domain_exception_maps_to_http_status(
    error_client: httpx.AsyncClient,
) -> None:
    """BitrixAuthError превращается в 401 с кодом ошибки и request_id."""
    response = await error_client.get("/raise/domain")
    assert response.status_code == 401
    payload = response.json()
    assert payload["error_code"] == "BITRIX_AUTH_ERROR"
    assert payload["message"] == "Authorization code is required"
    assert payload["request_id"]


async def test_entity_not_found_maps_to_404(
    error_client: httpx.AsyncClient,
) -> None:
    """EntityNotFoundError отдаёт 404 и детали сущности."""
    response = await error_client.get("/raise/not-found")
    assert response.status_code == 404
    payload = response.json()
    assert payload["error_code"] == "ENTITY_NOT_FOUND_ERROR"
    assert payload["details"] == {"entity": "Deal", "id": "42"}


async def test_validation_error_maps_to_422(
    error_client: httpx.AsyncClient,
) -> None:
    """Ошибка валидации запроса возвращается в едином формате."""
    response = await error_client.get("/validate", params={"limit": 0})
    assert response.status_code == 422
    payload = response.json()
    assert payload["error_code"] == "VALIDATION_ERROR"
    assert payload["details"]["errors"]


async def test_openapi_contains_bitrix_routes(client: httpx.AsyncClient) -> None:
    """Схема OpenAPI включает health и OAuth-маршруты Bitrix24."""
    response = await client.get("/api/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "/api/health/health" in paths
    assert "/api/v1/bitrix24/auth/callback" in paths
