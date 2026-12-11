"""
OAuth-эндпоинты Bitrix24.

Сценарий первичной авторизации:
1. Оператор открывает ``GET /api/v1/bitrix24/auth/url`` (или редирект
   ``/auth/start``) и попадает на страницу авторизации портала.
2. Портал возвращает код на ``GET /auth/callback``.
3. Код обменивается на токены, которые шифруются и сохраняются в Redis.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from core import get_settings
from core.exceptions.bitrix24 import BitrixAuthError
from core.logger import logger
from dependencies.bitrix_container import get_oauth_client
from integrations.bitrix_services.bitrix_oauth_client import BitrixOAuthClient
from schemas.response_schema import SuccessResponse


auth_router = APIRouter()
_templates_dir = f"{get_settings().app.base_dir}/templates"
templates = Jinja2Templates(directory=_templates_dir)

OAuthClientDep = Annotated[BitrixOAuthClient, Depends(get_oauth_client)]


@auth_router.get(
    "/auth/url",
    summary="Get Bitrix24 authorization URL",
    description="Returns the URL that starts the OAuth 2.0 flow.",
)
async def get_auth_url(oauth_client: OAuthClientDep) -> SuccessResponse:
    """Возвращает URL авторизации в Bitrix24."""
    return SuccessResponse(
        message="Authorization URL generated",
        data={
            "auth_url": oauth_client.get_auth_url(),
            "portal": oauth_client.portal_domain,
        },
    )


@auth_router.get(
    "/auth/start",
    summary="Start Bitrix24 authorization",
    description="Redirects the browser to the Bitrix24 OAuth page.",
    response_class=RedirectResponse,
    status_code=status.HTTP_307_TEMPORARY_REDIRECT,
)
async def start_auth(oauth_client: OAuthClientDep) -> RedirectResponse:
    """Перенаправляет браузер на страницу авторизации Bitrix24."""
    logger.info("Starting Bitrix24 OAuth flow")
    return RedirectResponse(
        url=oauth_client.get_auth_url(),
        status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    )


@auth_router.get(
    "/auth/callback",
    summary="OAuth 2.0 callback",
    description="Exchanges the authorization code for access and refresh tokens.",
    response_class=HTMLResponse,
)
async def handle_auth_callback(
    request: Request,
    oauth_client: OAuthClientDep,
    code: str | None = Query(default=None),
    error: str | None = Query(default=None),
    error_description: str | None = Query(default=None),
) -> HTMLResponse:
    """
    Обрабатывает callback OAuth 2.0.

    Обменивает код авторизации на токены и сохраняет их в Redis.

    Raises:
        BitrixAuthError: Если портал вернул ошибку или код отсутствует.
    """
    if error or error_description:
        error_msg = error_description or error or "Unknown OAuth error"
        logger.error(
            "Bitrix24 OAuth callback error",
            extra={"oauth_error": error, "provider": "bitrix24"},
        )
        raise BitrixAuthError(
            status_code=status.HTTP_400_BAD_REQUEST,
            error=error or "OAUTH_ERROR",
            error_description=error_description or "Unknown error",
            message=f"OAuth error: {error_msg}",
        )

    if not code:
        logger.warning("Authorization callback received without code parameter")
        raise BitrixAuthError(
            status_code=status.HTTP_400_BAD_REQUEST,
            message="Authorization code is required",
        )

    await oauth_client.fetch_token(code)
    logger.info(
        "Bitrix24 authorization completed successfully",
        extra={"provider": "bitrix24"},
    )
    return templates.TemplateResponse(
        request,
        "auth.html",
        context={
            "success": True,
            "portal": oauth_client.portal_domain,
            "project_name": get_settings().app.project_name,
        },
    )


@auth_router.get(
    "/auth/check",
    summary="Check Bitrix24 authorization",
    description="Verifies that a valid access token is available.",
)
async def check_auth(oauth_client: OAuthClientDep) -> SuccessResponse:
    """
    Проверяет наличие действующего access_token.

    Возвращает статус и (при отсутствии токена) URL авторизации.
    """
    try:
        await oauth_client.get_valid_token()
    except BitrixAuthError as e:
        details = e.details if isinstance(e.details, dict) else {}
        return SuccessResponse(
            message="Authorization required",
            data={
                "authorized": False,
                "auth_url": details.get("auth_url") or oauth_client.get_auth_url(),
            },
        )
    return SuccessResponse(
        message="Authorized",
        data={
            "authorized": True,
            "portal": oauth_client.portal_domain,
        },
    )
