"""Тесты иерархии исключений и их сериализации в ответ API."""

from __future__ import annotations

import pytest

from core.exceptions import (
    BaseAppException,
    BitrixApiError,
    BitrixAuthError,
    DatabaseConnectionError,
    EntityNotFoundError,
    ErrorCode,
    IntegrationNotConfiguredError,
    Provider,
    TelegramSendError,
    WhatsAppAuthError,
)


def test_base_exception_defaults() -> None:
    """Базовое исключение имеет код, сообщение, статус и словарь."""
    exc = BaseAppException()
    assert exc.error_code == ErrorCode.BASE_ERROR
    assert exc.status_code == 400
    assert exc.to_dict()["message"] == exc.message
    assert str(exc) == f"[{ErrorCode.BASE_ERROR}] {exc.message}"


def test_database_error_http_status() -> None:
    """Ошибка подключения к БД отдаётся как 503."""
    exc = DatabaseConnectionError(details={"host": "db"})
    assert exc.error_code == ErrorCode.DB_CONNECTION_ERROR
    assert exc.status_code == 503
    assert exc.details == {"host": "db"}


def test_bitrix_auth_error_keeps_oauth_fields() -> None:
    """OAuth-ошибка сохраняет error/error_description и попадает в dict."""
    exc = BitrixAuthError(
        error="invalid_grant",
        error_description="Bad refresh token",
        message="Bitrix authentication failed",
    )
    payload = exc.to_dict()
    assert payload["error_code"] == ErrorCode.BITRIX_AUTH_ERROR
    assert payload["error"] == "invalid_grant"
    assert payload["error_description"] == "Bad refresh token"
    assert payload["status_code"] == 401


def test_bitrix_api_error_not_found_detection() -> None:
    """BitrixApiError распознаёт ошибку 'Not found' с HTTP 400."""
    exc = BitrixApiError(
        error="ERROR_CORE",
        error_description="Not found",
        status_code=400,
    )
    assert exc.is_expected_error("Not found")
    assert exc.is_not_found_error()


def test_entity_not_found_message() -> None:
    """EntityNotFoundError формирует сообщение и детали."""
    exc = EntityNotFoundError(entity_name="Deal", entity_id=42)
    assert exc.status_code == 404
    assert "42" in exc.message
    assert exc.details == {"entity": "Deal", "id": "42"}


@pytest.mark.parametrize(
    ("exc", "provider", "code"),
    [
        (TelegramSendError(), Provider.TELEGRAM, ErrorCode.TELEGRAM_SEND_ERROR),
        (WhatsAppAuthError(), Provider.WHATSAPP, ErrorCode.WHATSAPP_AUTH_ERROR),
        (
            IntegrationNotConfiguredError(),
            Provider.API,
            ErrorCode.INTEGRATION_NOT_CONFIGURED,
        ),
    ],
)
def test_integration_errors_carry_provider(
    exc: BaseAppException, provider: Provider, code: ErrorCode
) -> None:
    """Ошибки интеграций содержат провайдера и собственный код."""
    assert exc.error_code == code
    assert exc.to_dict()["provider"] == str(provider)


def test_exceptions_are_base_app_exceptions() -> None:
    """Все доменные исключения наследуются от BaseAppException."""
    for exc_class in (
        BitrixAuthError,
        BitrixApiError,
        DatabaseConnectionError,
        TelegramSendError,
        EntityNotFoundError,
    ):
        assert issubclass(exc_class, BaseAppException)
