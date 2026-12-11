"""
Исключения токенов и шифрования.

Используются в :mod:`services.token_services`: шифрование Fernet и
хранение токенов в Redis.
"""

from __future__ import annotations

from .base import BaseAppException
from .enums import ErrorCode


# ===== Шифрование =====
class CipherError(BaseAppException):
    """Базовое исключение для операций шифрования."""

    DEFAULT_MESSAGE = "Cipher error"
    error_code = ErrorCode.CIPHER_ERROR
    http_status = 500


class CipherEncryptionError(CipherError):
    """Ошибка шифрования."""

    DEFAULT_MESSAGE = "Cipher encryption error"
    error_code = ErrorCode.CIPHER_ENCRYPTION_ERROR


class CipherDecryptionError(CipherError):
    """Ошибка дешифрования."""

    DEFAULT_MESSAGE = "Cipher decryption error"
    error_code = ErrorCode.CIPHER_DECRYPTION_ERROR


class CipherInvalidTokenError(CipherDecryptionError):
    """Токен недействителен или повреждён."""

    DEFAULT_MESSAGE = "Cipher invalid token"
    error_code = ErrorCode.CIPHER_INVALID_TOKEN


class CipherConfigurationError(CipherError):
    """Некорректная конфигурация шифратора (ключ)."""

    DEFAULT_MESSAGE = "Cipher configuration error"
    error_code = ErrorCode.CIPHER_CONFIGURATION_ERROR


# ===== Хранилище токенов =====
class TokenStorageError(BaseAppException):
    """Базовое исключение для ошибок хранилища токенов."""

    DEFAULT_MESSAGE = "Token storage error"
    error_code = ErrorCode.TOKEN_STORAGE_ERROR
    http_status = 503


class StorageConnectionError(TokenStorageError):
    """Ошибка подключения к Redis или выполнения команды."""

    DEFAULT_MESSAGE = "Storage connection error"
    error_code = ErrorCode.STORAGE_CONNECTION_ERROR


class TokenSaveError(TokenStorageError):
    """Ошибка сохранения токена."""

    DEFAULT_MESSAGE = "Token save error"
    error_code = ErrorCode.TOKEN_SAVE_ERROR


class TokenDeleteError(TokenStorageError):
    """Ошибка удаления токена."""

    DEFAULT_MESSAGE = "Token delete error"
    error_code = ErrorCode.TOKEN_DELETE_ERROR


class InvalidTokenTypeError(TokenStorageError):
    """Передан некорректный тип токена."""

    DEFAULT_MESSAGE = "Invalid token type error"
    error_code = ErrorCode.INVALID_TOKEN_TYPE_ERROR
    http_status = 500


class TokenStorageInitError(TokenStorageError):
    """Ошибка инициализации хранилища токенов."""

    DEFAULT_MESSAGE = "Token storage init error"
    error_code = ErrorCode.TOKEN_STORAGE_INIT_ERROR
    http_status = 500
