"""
Исключения обработки файлов.

Платформа пересылает вложения (документы, изображения, архивы), поэтому
ошибки размера, типа и загрузки вынесены в отдельную иерархию.
"""

from __future__ import annotations

from .base import BaseAppException
from .enums import ErrorCode


class FileError(BaseAppException):
    """Базовое исключение для ошибок работы с файлами."""

    DEFAULT_MESSAGE = "File processing error"
    error_code = ErrorCode.FILE_PROCESSING_ERROR
    http_status = 400


class FileMissingError(FileError):
    """Файл не найден."""

    DEFAULT_MESSAGE = "File not found"
    error_code = ErrorCode.FILE_NOT_FOUND_ERROR
    http_status = 404


class FileEmptyError(FileError):
    """Файл пустой."""

    DEFAULT_MESSAGE = "File is empty"
    error_code = ErrorCode.FILE_EMPTY


class FileTooLargeError(FileError):
    """Размер файла превышает лимит."""

    DEFAULT_MESSAGE = "File size exceeds the limit"
    error_code = ErrorCode.FILE_TOO_LARGE
    http_status = 413


class FileTypeNotSupportedError(FileError):
    """Тип файла не поддерживается."""

    DEFAULT_MESSAGE = "File type is not supported"
    error_code = ErrorCode.FILE_TYPE_NOT_SUPPORTED
    http_status = 415


class FileUploadError(FileError):
    """Ошибка загрузки файла."""

    DEFAULT_MESSAGE = "File upload failed"
    error_code = ErrorCode.FILE_UPLOAD_ERROR
    http_status = 502


class FileDownloadError(FileError):
    """Ошибка скачивания файла."""

    DEFAULT_MESSAGE = "File download failed"
    error_code = ErrorCode.FILE_DOWNLOAD_ERROR
    http_status = 502
