"""Тесты шифрования и контекста логирования."""

from __future__ import annotations

import json
import logging

import pytest

from core.exceptions.app_token import (
    CipherConfigurationError,
    CipherDecryptionError,
)
from core.logging.context import (
    bind_log_context,
    get_job_name,
    get_request_id,
    get_run_id,
    log_run,
    reset_log_context,
)
from core.logging.filters import CallerInfoFilter, split_qualname
from core.logging.formatters import SeqClefFormatter
from services.token_services.token_cipher import TokenCipher


# ===== TokenCipher =====
async def test_cipher_roundtrip(fernet_key: str) -> None:
    """Шифрование и дешифрование возвращают исходное значение."""
    cipher = TokenCipher(fernet_key)
    encrypted = await cipher.encrypt("access-token-value")
    assert isinstance(encrypted, bytes)
    assert await cipher.decrypt(encrypted) == "access-token-value"


async def test_cipher_rejects_empty_key() -> None:
    """Пустой ключ — ошибка конфигурации."""
    with pytest.raises(CipherConfigurationError):
        TokenCipher("")


async def test_cipher_rejects_empty_payload(fernet_key: str) -> None:
    """Пустые данные дешифровать нельзя."""
    cipher = TokenCipher(fernet_key)
    with pytest.raises(CipherDecryptionError):
        await cipher.decrypt(b"")


# ===== Контекст =====
def test_bind_and_reset_context() -> None:
    """Контекст корреляции устанавливается и откатывается."""
    tokens = bind_log_context(request_id="req-1", run_id="run-1")
    assert get_request_id() == "req-1"
    assert get_run_id() == "run-1"
    reset_log_context(tokens)
    assert get_request_id() is None
    assert get_run_id() is None


def test_log_run_sets_job_context() -> None:
    """log_run выдаёт run_id и имя задачи на время блока."""
    with log_run("sync_deals") as run_id:
        assert get_run_id() == run_id
        assert get_job_name() == "sync_deals"
    assert get_run_id() is None
    assert get_job_name() is None


def test_split_qualname() -> None:
    """co_qualname разбирается на класс и метод."""
    assert split_qualname("BitrixAPIClient.call_api") == (
        "BitrixAPIClient",
        "call_api",
    )
    assert split_qualname("helper") == (None, "helper")
    assert split_qualname("f.<locals>.inner") == (None, "inner")


# ===== Фильтр и форматтер =====
def _make_record(message: str = "test message") -> logging.LogRecord:
    """Создаёт запись лога для прямой проверки фильтра/форматтера."""
    return logging.LogRecord(
        name="data_bridge",
        level=logging.INFO,
        pathname="/app/src/core/logger.py",
        lineno=42,
        msg=message,
        args=(),
        exc_info=None,
        func="BitrixAPIClient.call_api",
    )


def test_caller_filter_enriches_record() -> None:
    """Фильтр добавляет модуль, класс, метод, сервис и request_id."""
    record = _make_record()
    tokens = bind_log_context(request_id="req-42")
    try:
        CallerInfoFilter("data_bridge", "test").filter(record)
    finally:
        reset_log_context(tokens)
    assert record.request_id == "req-42"
    assert record.correlation_id == "req-42"
    assert record.service == "data_bridge"
    assert record.environment == "test"
    assert record.class_name == "BitrixAPIClient"
    assert record.method_name == "call_api"


def test_seq_formatter_produces_clef_event() -> None:
    """Форматтер Seq выдаёт валидный JSON с Timestamp и Properties."""
    record = _make_record("Deal 42 updated")
    record.class_name = "DealService"
    record.method_name = "update"
    record.request_id = "req-7"
    event = json.loads(SeqClefFormatter().format(record))

    assert event["Level"] == "INFO"
    assert event["Timestamp"].endswith("Z")
    assert event["MessageTemplate"] == "Deal 42 updated"
    assert event["Properties"]["SourceClass"] == "DealService"
    assert event["Properties"]["request_id"] == "req-7"


def test_seq_formatter_escapes_braces() -> None:
    """Фигурные скобки экранируются, чтобы Seq не считал их шаблоном."""
    record = _make_record('payload {"a": 1}')
    event = json.loads(SeqClefFormatter().format(record))
    assert event["MessageTemplate"] == 'payload {{"a": 1}}'
