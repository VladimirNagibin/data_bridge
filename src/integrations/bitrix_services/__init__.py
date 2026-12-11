"""
Клиенты Bitrix24.

Публичный API пакета: HTTP-транспорт, OAuth, REST API и базовый клиент
сущностей. Конкретные клиенты сущностей (сделки, контакты, товары)
добавляются вместе с моделями и схемами.
"""

from __future__ import annotations

from .base_bitrix_client import BaseBitrixEntityClient
from .bitrix_api_client import BitrixAPIClient
from .bitrix_http_client import BitrixHTTPClient
from .bitrix_oauth_client import BitrixOAuthClient
from .decorators import handle_bitrix_errors


__all__ = [
    "BaseBitrixEntityClient",
    "BitrixAPIClient",
    "BitrixHTTPClient",
    "BitrixOAuthClient",
    "handle_bitrix_errors",
]
