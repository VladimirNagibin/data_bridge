"""Тесты хранилища токенов: шифрование, base64-упаковка, TTL, удаление."""

from __future__ import annotations

import pytest

from core.exceptions.app_token import InvalidTokenTypeError
from services.token_services.token_cipher import TokenCipher
from services.token_services.token_storage import TokenStorage


class FakeRedis:
    """Минимальная замена redis.asyncio.Redis (decode_responses=True)."""

    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self.ttl: dict[str, int | None] = {}

    async def set(self, name: str, value: str, ex: int | None = None) -> bool:
        self.data[name] = value
        self.ttl[name] = ex
        return True

    async def get(self, name: str) -> str | None:
        return self.data.get(name)

    async def delete(self, name: str) -> int:
        self.ttl.pop(name, None)
        return 1 if self.data.pop(name, None) is not None else 0


@pytest.fixture
def storage(fernet_key: str) -> tuple[TokenStorage, FakeRedis]:
    """Хранилище поверх FakeRedis с реальным шифратором."""
    redis = FakeRedis()
    return TokenStorage(redis, TokenCipher(fernet_key)), redis  # type: ignore[arg-type]


async def test_save_and_get_roundtrip(
    storage: tuple[TokenStorage, FakeRedis],
) -> None:
    """Токен сохраняется зашифрованным и читается обратно."""
    token_storage, redis = storage
    await token_storage.save_token("secret-token", "access_token", expire_seconds=60)

    key = "access_token:1:B24"
    assert key in redis.data
    assert "secret-token" not in redis.data[key]  # в Redis только шифротекст
    assert redis.ttl[key] == 60
    assert await token_storage.get_token("access_token") == "secret-token"


async def test_missing_token_returns_none(
    storage: tuple[TokenStorage, FakeRedis],
) -> None:
    """Отсутствующий токен возвращает None."""
    token_storage, _ = storage
    assert await token_storage.get_token("refresh_token") is None


async def test_delete_token(storage: tuple[TokenStorage, FakeRedis]) -> None:
    """Удаление возвращает True только для существующего токена."""
    token_storage, _ = storage
    await token_storage.save_token("refresh", "refresh_token")
    assert await token_storage.delete_token("refresh_token") is True
    assert await token_storage.delete_token("refresh_token") is False


async def test_invalid_token_type_rejected(
    storage: tuple[TokenStorage, FakeRedis],
) -> None:
    """Недопустимый тип токена — ошибка."""
    token_storage, _ = storage
    with pytest.raises(InvalidTokenTypeError):
        await token_storage.get_token("bearer")  # type: ignore[arg-type]


async def test_corrupted_payload_returns_none(
    storage: tuple[TokenStorage, FakeRedis],
) -> None:
    """Повреждённый base64 не роняет приложение, а даёт None."""
    token_storage, redis = storage
    redis.data["access_token:1:B24"] = "not-a-base64-token!!!"
    assert await token_storage.get_token("access_token") is None
