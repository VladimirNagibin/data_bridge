"""Тесты маскирования секретов в логах."""

from __future__ import annotations

from core.logging.redaction import (
    REDACTED,
    is_secret_field_name,
    redact_key_value,
    redact_log_value,
    redact_text,
    redact_url,
)


def test_secret_field_value_is_fully_redacted() -> None:
    """Поля с секретным именем маскируются целиком."""
    assert redact_key_value("client_secret", "abc123") == REDACTED
    assert redact_key_value("access_token", "abc123") == REDACTED
    assert is_secret_field_name("webhook_token")


def test_safe_fields_are_not_redacted() -> None:
    """Служебные поля не считаются секретами."""
    assert not is_secret_field_name("token_type")
    assert redact_key_value("token_type", "access_token") == "access_token"


def test_url_query_is_stripped() -> None:
    """Query-строка URL заменяется на redacted."""
    redacted = redact_url(
        "https://portal.bitrix24.ru/rest/1/abcdef/crm.deal.list?select=ID"
    )
    assert "abcdef" in redacted  # путь (webhook) остаётся видимым
    assert redacted.endswith("?redacted")
    assert "select=ID" not in redacted


def test_text_redacts_assignments_and_urls() -> None:
    """Секреты в произвольном тексте маскируются."""
    text = "call https://api.example.com/v1?access_token=secret123"
    assert "secret123" not in redact_text(text)
    assert "[REDACTED]" in redact_text("password=hunter2")


def test_nested_structures_are_redacted() -> None:
    """Вложенные словари и списки маскируются рекурсивно."""
    payload = {
        "auth": "abc",
        "nested": {"client_secret": "top-secret", "safe": "value"},
        "items": [{"password": "p"}, {"value": "ok"}],
    }
    redacted = redact_log_value("payload", payload)
    assert redacted["nested"]["client_secret"] == REDACTED
    assert redacted["nested"]["safe"] == "value"
    assert redacted["items"][0]["password"] == REDACTED
    assert redacted["items"][1]["value"] == "ok"
