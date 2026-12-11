"""
Шифрование токенов (Fernet).

Синхронные криптографические операции выполняются в отдельном потоке
через ``asyncio.to_thread``, чтобы не блокировать event loop.
"""

from __future__ import annotations

import asyncio

from cryptography.fernet import Fernet, InvalidToken

from core.exceptions.app_token import (
    CipherConfigurationError,
    CipherDecryptionError,
    CipherEncryptionError,
    CipherInvalidTokenError,
)
from core.logger import logger


class TokenCipher:
    """Асинхронный шифратор/дешифратор на основе Fernet."""

    def __init__(self, encryption_key: str) -> None:
        """
        Args:
            encryption_key: Валидный Fernet-ключ.

        Raises:
            CipherConfigurationError: Если ключ пустой или неверного формата.
        """
        self._validate_key_not_empty(encryption_key)
        try:
            self._cipher = Fernet(encryption_key.encode())
        except (ValueError, TypeError) as e:
            logger.critical("Invalid encryption key format: %s", e)
            raise CipherConfigurationError(
                message="Invalid encryption key configuration"
            ) from e

    async def encrypt(self, data: str) -> bytes:
        """
        Шифрует строку.

        Args:
            data: Исходная строка (не пустая).

        Returns:
            Зашифрованные данные.

        Raises:
            CipherEncryptionError: При любой ошибке шифрования.
        """
        self._validate_data_not_empty(data)
        try:
            return await asyncio.to_thread(self._encrypt_sync, data)
        except Exception as e:
            logger.error("Encryption failed: %s", e)
            raise CipherEncryptionError(message="Token encryption error") from e

    async def decrypt(self, encrypted_data: bytes) -> str:
        """
        Дешифрует байтовые данные.

        Args:
            encrypted_data: Зашифрованные данные.

        Returns:
            Расшифрованная строка.

        Raises:
            CipherInvalidTokenError: Если токен повреждён или недействителен.
            CipherDecryptionError: При прочих ошибках дешифрования.
        """
        self._validate_bytes_not_empty(encrypted_data)
        try:
            return await asyncio.to_thread(self._decrypt_sync, encrypted_data)
        except InvalidToken as e:
            logger.warning("Invalid token decryption attempt")
            raise CipherInvalidTokenError(message="Invalid or corrupted token") from e
        except Exception as e:
            logger.error("Decryption failed: %s", e)
            raise CipherDecryptionError(message="Token decryption error") from e

    # ----- Приватные методы -----
    def _encrypt_sync(self, data: str) -> bytes:
        """Синхронное шифрование (в отдельном потоке)."""
        return self._cipher.encrypt(data.encode())

    def _decrypt_sync(self, encrypted_data: bytes) -> str:
        """Синхронное дешифрование (в отдельном потоке)."""
        return self._cipher.decrypt(encrypted_data).decode()

    @staticmethod
    def _validate_key_not_empty(key: str) -> None:
        """Проверяет, что ключ не пустой."""
        if not key or not key.strip():
            raise CipherConfigurationError(message="Encryption key cannot be empty")

    @staticmethod
    def _validate_data_not_empty(data: str) -> None:
        """Проверяет, что данные для шифрования не пустые."""
        if not data:
            raise CipherEncryptionError(message="Cannot encrypt empty string")

    @staticmethod
    def _validate_bytes_not_empty(data: bytes) -> None:
        """Проверяет, что данные для дешифрования не пустые."""
        if not data:
            raise CipherDecryptionError(message="Cannot decrypt empty data")
