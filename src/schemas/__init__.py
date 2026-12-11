"""
Pydantic-схемы приложения.

Пакет содержит:
- ``response_schema`` — единый формат ответов API;
- ``base_schemas``, ``data_mapping``, ``bitrix_validators``, ``field_schemas``
  — инфраструктуру преобразования данных Bitrix24 в DTO и обратно;
- ``enums`` — перечисления предметной области.

Схемы конкретных сущностей (сделки, контакты, товары) добавляются
вместе с моделями.
"""

from __future__ import annotations

from .base_schemas import CommonFieldMixin, ListResponseSchema
from .enums import CommunicationType, EntityType, StageSemanticEnum
from .response_schema import BaseResponse, ErrorResponse, SuccessResponse


__all__ = [
    "BaseResponse",
    "CommonFieldMixin",
    "CommunicationType",
    "EntityType",
    "ErrorResponse",
    "ListResponseSchema",
    "StageSemanticEnum",
    "SuccessResponse",
]
