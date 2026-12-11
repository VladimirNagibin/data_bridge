"""
Общие фикстуры и настройки тестового окружения.

Переменные окружения выставляются до импорта ``core``, чтобы валидаторы
настроек не зависели от локального ``.env`` и не требовали реальных
секретов. Тесты не поднимают внешние сервисы: PostgreSQL, Redis и
RabbitMQ не используются (кроме интеграционных тестов с маркером
``integration``).
"""

from __future__ import annotations

import os

import pytest


# Валидный Fernet-ключ только для тестов.
TEST_FERNET_KEY = "r8MMmTXlhXr7iAK8HxbQ4EmHNADu-65lKpE_NsxEPzg="

os.environ.update(
    {
        "APP_RELOAD": "true",
        "APP_LOG_LEVEL": "INFO",
        "APP_LOG_TO_FILE": "false",
        "APP_SERVICE_NAME": "data_bridge_test",
        "SEQ_ENABLED": "false",
        "SEQ_URL": "http://seq:80",
        "SEQ_ENVIRONMENT": "test",
        "SEQ_LEVEL": "INFO",
        "ENCRYPTION_KEY": TEST_FERNET_KEY,
        "AUTH_SECRET_KEY": "test-secret-key-0123456789-0123456789",
        "POSTGRES_HOST": "localhost",
        "POSTGRES_PASSWORD": "test-password",
        "POSTGRES_DB": "data_bridge_test",
        "REDIS_PASSWORD": "test-password",
        "RABBIT_ENABLED": "false",
        "BITRIX_PORTAL_URL": "https://example.bitrix24.ru",
        "BITRIX_REDIRECT_URI": "http://localhost:8000/api/v1/bitrix24/auth/callback",
    }
)


@pytest.fixture(scope="session")
def fernet_key() -> str:
    """Валидный Fernet-ключ для тестов шифрования."""
    return TEST_FERNET_KEY
