"""
Health-check эндпоинты.

- ``GET /api/health/health`` — liveness: процесс жив, зависимости не
  проверяются (используется Docker healthcheck).
- ``GET /api/health/ready`` — readiness: проверяет PostgreSQL, Redis и
  RabbitMQ; возвращает 503, если обязательная зависимость недоступна.
- ``GET /api/health/`` — простая HTML-страница для ручной проверки.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from core import get_settings
from db.postgres import DatabaseHealthCheck
from db.rabbit import rabbit_health_check
from db.redis import redis_health_check
from schemas.response_schema import ErrorResponse, SuccessResponse


if TYPE_CHECKING:
    from fastapi import Request


health_router = APIRouter()
templates = Jinja2Templates(directory=f"{get_settings().app.base_dir}/templates")


@health_router.get(
    "/health",
    summary="Liveness probe",
    description="Returns 200 when the application process is alive.",
)
async def health_check() -> SuccessResponse:
    """Liveness-проверка приложения."""
    return SuccessResponse(
        message="check was successful",
        data={"status": "healthy"},
    )


@health_router.get(
    "/ready",
    summary="Readiness probe",
    description="Checks PostgreSQL, Redis and RabbitMQ availability.",
    responses={503: {"model": ErrorResponse}},
)
async def readiness_check() -> SuccessResponse:
    """
    Readiness-проверка зависимостей.

    Returns:
        SuccessResponse: если все обязательные зависимости доступны.

    Raises:
        HTTPException: 503 со списком недоступных зависимостей.
    """
    checks = {
        "database": await DatabaseHealthCheck.is_healthy(),
        "redis": await redis_health_check(),
        "rabbitmq": await rabbit_health_check(),
    }
    failed = [name for name, ok in checks.items() if not ok]
    if failed:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "message": "Service dependencies are unavailable",
                "failed": failed,
                "checks": checks,
            },
        )
    return SuccessResponse(
        message="ready",
        data={"status": "ready", "checks": checks},
    )


@health_router.get(
    "/",
    summary="Health page",
    description="Simple HTML page for manual checks.",
    response_class=HTMLResponse,
    include_in_schema=False,
)
async def health_page(request: Request) -> HTMLResponse:
    """HTML-страница состояния сервиса."""
    return templates.TemplateResponse(
        request,
        "base.html",
        context={"project_name": get_settings().app.project_name},
    )
