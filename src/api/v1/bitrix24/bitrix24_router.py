"""Роутер Bitrix24: авторизация и (в дальнейшем) вебхуки."""

from __future__ import annotations

from fastapi import APIRouter

from .auth import auth_router


bitrix24_router = APIRouter()

bitrix24_router.include_router(auth_router, prefix="", tags=["bitrix24-auth"])
