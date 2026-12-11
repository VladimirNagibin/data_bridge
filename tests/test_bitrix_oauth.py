"""Тесты OAuth-клиента и REST API-клиента Bitrix24 (без сети)."""

from __future__ import annotations

from typing import Any

import pytest

from core.exceptions.bitrix24 import BitrixAuthError
from integrations.bitrix_services.bitrix_oauth_client import BitrixOAuthClient
from services.token_services.token_storage import TokenType


class FakeTokenStorage:
    """Хранилище токенов в памяти для тестов."""

    def __init__(self, tokens: dict[str, str] | None = None) -> None:
        self.tokens = tokens or {}
        self.saved: dict[str, tuple[str, int | None]] = {}

    async def get_token(
        self,
        token_type: TokenType,
        user_id: str | None = None,
        provider: str | None = None,
    ) -> str | None:
        return self.tokens.get(token_type)

    async def save_token(
        self,
        token: str,
        token_type: TokenType,
        user_id: str | None = None,
        provider: str | None = None,
        expire_seconds: int = 0,
    ) -> None:
        self.saved[token_type] = (token, expire_seconds)
        self.tokens[token_type] = token

    async def delete_token(
        self,
        token_type: TokenType,
        user_id: str | None = None,
        provider: str | None = None,
    ) -> bool:
        return self.tokens.pop(token_type, None) is not None


def _client(storage: FakeTokenStorage) -> BitrixOAuthClient:
    return BitrixOAuthClient(
        token_storage=storage,  # type: ignore[arg-type]
        portal_domain="https://example.bitrix24.ru",
        client_id="local.123",
        client_secret="secret",
        redirect_uri="http://localhost/api/v1/bitrix24/auth/callback",
    )


def test_auth_url_contains_oauth_parameters() -> None:
    """URL авторизации содержит client_id, redirect_uri и response_type."""
    url = _client(FakeTokenStorage()).get_auth_url()
    assert url.startswith("https://example.bitrix24.ru/oauth/authorize/?")
    assert "client_id=local.123" in url
    assert "response_type=code" in url
    assert "redirect_uri=http" in url


async def test_valid_token_is_returned_from_storage() -> None:
    """Если access_token есть в хранилище, он возвращается без запросов."""
    client = _client(FakeTokenStorage({"access_token": "token-1"}))
    assert await client.get_valid_token() == "token-1"


async def test_missing_tokens_require_reauthorization() -> None:
    """Без токенов клиент требует переавторизацию и отдаёт auth_url."""
    client = _client(FakeTokenStorage())
    with pytest.raises(BitrixAuthError) as exc_info:
        await client.get_valid_token()
    assert exc_info.value.error == "AUTHENTICATION_REQUIRED"
    assert exc_info.value.details
    assert str(exc_info.value.details["auth_url"]).startswith(
        "https://example.bitrix24.ru/oauth/authorize/"
    )


class _StaticResponse:
    """Минимальный ответ httpx для подмены сетевого вызова."""

    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload
        self.status_code = 200
        self.text = ""

    def json(self) -> dict[str, Any]:
        return self._payload

    @property
    def headers(self) -> dict[str, str]:
        return {}


async def test_save_tokens_persists_both_tokens() -> None:
    """Токены из ответа портала сохраняются с TTL."""
    storage = FakeTokenStorage()
    client = _client(storage)
    await client._save_tokens(
        {
            "access_token": "a-1",
            "refresh_token": "r-1",
            "expires_in": "3600",
        }
    )
    assert storage.tokens["access_token"] == "a-1"
    assert storage.tokens["refresh_token"] == "r-1"
    assert storage.saved["access_token"][1] == 3600
