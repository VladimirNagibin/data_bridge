"""
Публичный API системы исключений.

Импорт из одного места упрощает использование и позволяет держать
иерархию в отдельных модулях::

    from core.exceptions import BitrixAuthError, DatabaseError
"""

from __future__ import annotations

from .app_token import (
    CipherConfigurationError,
    CipherDecryptionError,
    CipherEncryptionError,
    CipherError,
    CipherInvalidTokenError,
    InvalidTokenTypeError,
    StorageConnectionError,
    TokenDeleteError,
    TokenSaveError,
    TokenStorageError,
    TokenStorageInitError,
)
from .base import BaseAppException, DomainError
from .bitrix24 import (
    Bitrix24Error,
    BitrixApiError,
    BitrixAuthError,
    BitrixParseError,
    BitrixTypeError,
    BitrixValidationError,
)
from .bitrix24_container import (
    BitrixContainerError,
    BitrixContainerInitError,
    BitrixEntityClientInitError,
)
from .database import (
    CommunicationChannelTypeError,
    CommunicationChannelValueError,
    CommunicationError,
    DatabaseConnectionError,
    DatabaseError,
    DatabaseLoadError,
)
from .entities import (
    EntityConflictError,
    EntityError,
    EntityNotFoundError,
    EntityValidationError,
    UserEntityError,
    UserNotFoundError,
)
from .enums import ErrorCode, ErrorMessages
from .file import (
    FileDownloadError,
    FileEmptyError,
    FileError,
    FileMissingError,
    FileTooLargeError,
    FileTypeNotSupportedError,
    FileUploadError,
)
from .integration import (
    EmailError,
    EmailFetchError,
    EmailSendError,
    ExternalServiceError,
    IntegrationError,
    IntegrationNotConfiguredError,
    IntegrationRateLimitedError,
    IntegrationTimeoutError,
    IntegrationUnavailableError,
    Provider,
    TelegramAuthError,
    TelegramError,
    TelegramSendError,
    WebhookSecurityError,
    WebhookValidationError,
    WhatsAppAuthError,
    WhatsAppError,
    WhatsAppSendError,
)
from .queue import (
    QueueConnectionError,
    QueueConsumeError,
    QueueError,
    QueueNotInitializedError,
    QueuePublishError,
)
from .redis import (
    RedisManagerAuthError,
    RedisManagerConnectionError,
    RedisManagerError,
    RedisManagerNotInitializedError,
    RedisManagerTimeoutError,
)
from .schemas import (
    ComparisonError,
    FieldComparisonError,
    NegativeValueError,
    PaginationError,
    SchemaError,
    SchemaValidationError,
)
from .settings import (
    InvalidSettingsValueError,
    ProductionSettingsError,
    SettingsError,
    SettingsLoadError,
)


__all__ = [  # noqa: RUF022 - сгруппировано по смыслу
    # base
    "BaseAppException",
    "DomainError",
    "ErrorCode",
    "ErrorMessages",
    # settings
    "SettingsError",
    "InvalidSettingsValueError",
    "SettingsLoadError",
    "ProductionSettingsError",
    # database
    "DatabaseError",
    "DatabaseConnectionError",
    "DatabaseLoadError",
    "CommunicationError",
    "CommunicationChannelTypeError",
    "CommunicationChannelValueError",
    # redis
    "RedisManagerError",
    "RedisManagerConnectionError",
    "RedisManagerAuthError",
    "RedisManagerNotInitializedError",
    "RedisManagerTimeoutError",
    # queue
    "QueueError",
    "QueueConnectionError",
    "QueueNotInitializedError",
    "QueuePublishError",
    "QueueConsumeError",
    # schemas
    "SchemaError",
    "ComparisonError",
    "FieldComparisonError",
    "PaginationError",
    "SchemaValidationError",
    "NegativeValueError",
    # entities
    "EntityError",
    "EntityNotFoundError",
    "EntityConflictError",
    "EntityValidationError",
    "UserEntityError",
    "UserNotFoundError",
    # bitrix24
    "Bitrix24Error",
    "BitrixValidationError",
    "BitrixParseError",
    "BitrixTypeError",
    "BitrixAuthError",
    "BitrixApiError",
    "BitrixContainerError",
    "BitrixContainerInitError",
    "BitrixEntityClientInitError",
    # tokens
    "CipherError",
    "CipherEncryptionError",
    "CipherDecryptionError",
    "CipherInvalidTokenError",
    "CipherConfigurationError",
    "TokenStorageError",
    "StorageConnectionError",
    "TokenSaveError",
    "TokenDeleteError",
    "InvalidTokenTypeError",
    "TokenStorageInitError",
    # files
    "FileError",
    "FileMissingError",
    "FileEmptyError",
    "FileTooLargeError",
    "FileTypeNotSupportedError",
    "FileUploadError",
    "FileDownloadError",
    # integrations
    "Provider",
    "IntegrationError",
    "IntegrationNotConfiguredError",
    "IntegrationUnavailableError",
    "IntegrationTimeoutError",
    "IntegrationRateLimitedError",
    "TelegramError",
    "TelegramAuthError",
    "TelegramSendError",
    "WhatsAppError",
    "WhatsAppAuthError",
    "WhatsAppSendError",
    "EmailError",
    "EmailSendError",
    "EmailFetchError",
    "WebhookValidationError",
    "WebhookSecurityError",
    "ExternalServiceError",
]
