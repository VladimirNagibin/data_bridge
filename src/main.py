"""
Точка входа приложения.

Собирает FastAPI-приложение: маршруты, middleware, обработчики исключений,
статические файлы и жизненный цикл зависимостей (БД, Redis, RabbitMQ,
DI-контейнер Bitrix24).

Логирование настраивается при импорте :mod:`core.logger` — до создания
приложения, чтобы uvicorn и старт зависимостей попадали в Seq с общим
контекстом.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from api.health_checker import health_router
from api.v1.v1_router import v1_router
from core import get_settings
from core.exceptions import BaseAppException, ErrorCode
from core.logger import logger
from core.logging.context import get_request_id
from db.postgres import db_manager
from db.rabbit import close_rabbit, init_rabbit
from db.redis import close_redis, init_redis
from dependencies.bitrix_container import (
    initialize_bitrix_container,
    shutdown_bitrix_container,
)
from middleware.request_context import (
    EXECUTION_TIME_HEADER,
    REQUEST_ID_HEADER,
    RequestContextMiddleware,
)
from schemas.response_schema import ErrorResponse


# ===== Константы =====
STATIC_DIR_NAME = "static"
TEMPLATES_DIR_NAME = "templates"
DOCS_TAGS = [
    {"name": "health", "description": "Health and readiness probes"},
    {"name": "bitrix24", "description": "Bitrix24 integration"},
]


# ===== Lifespan =====
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """
    Управляет жизненным циклом приложения.

    Обязательные зависимости (PostgreSQL, Redis, DI-контейнер Bitrix24)
    инициализируются до приёма трафика; при их недоступности приложение
    завершается, чтобы оркестратор перезапустил контейнер. RabbitMQ
    опционален: ошибка подключения логируется, сервис продолжает работу.

    Yields:
        None
    """
    settings = get_settings()
    logger.info(
        "Starting %s",
        app.title,
        extra={
            "environment": settings.seq.environment,
            "log_level": str(settings.app.log_level),
            "version": app.version,
        },
    )
    try:
        await db_manager.initialize()
        await init_redis()
        await initialize_bitrix_container()
    except BaseAppException as e:
        logger.critical(
            "Fatal error during startup: %s",
            e,
            extra={"error_code": e.error_code, "details": e.details},
        )
        raise

    try:
        await init_rabbit()
    except BaseAppException as e:
        logger.error(
            "RabbitMQ is unavailable, continuing without event publishing: %s",
            e,
        )

    yield

    logger.info("Shutting down %s", app.title)
    await close_rabbit()
    await shutdown_bitrix_container()
    await close_redis()
    await db_manager.dispose()
    logger.info("Application shutdown complete")


# ===== Маршруты =====
def configure_routes(app: FastAPI) -> None:
    """Подключает роутеры к приложению."""
    settings = get_settings()
    app.include_router(
        health_router,
        prefix=f"{settings.app.api_prefix}/health",
        tags=["health"],
    )
    app.include_router(
        v1_router,
        prefix=f"{settings.app.api_prefix}/v1",
        tags=["v1"],
    )


# ===== Обработчики исключений =====
def _error_response(
    request: Request,
    *,
    status_code: int,
    error_code: str,
    message: str,
    details: object = None,
) -> JSONResponse:
    """Формирует единый JSON-ответ об ошибке с заголовками трассировки."""
    request_id = getattr(request.state, "request_id", None) or get_request_id()
    payload = ErrorResponse(
        error_code=error_code,
        message=message,
        details=details if isinstance(details, dict) else None,
        request_id=request_id,
    ).model_dump(mode="json")
    headers = {REQUEST_ID_HEADER: request_id or ""}
    if execution_time := request.headers.get(EXECUTION_TIME_HEADER):
        headers[EXECUTION_TIME_HEADER] = execution_time
    return JSONResponse(
        status_code=status_code,
        content=payload,
        headers=headers,
    )


def configure_exception_handlers(app: FastAPI) -> None:
    """Регистрирует глобальные обработчики исключений."""

    @app.exception_handler(BaseAppException)
    async def handle_base_app_exception(  # pyright: ignore[reportUnusedFunction]
        request: Request, exc: BaseAppException
    ) -> JSONResponse:
        """Обрабатывает все бизнес-исключения приложения."""
        logger.warning(
            "Application error",
            extra={
                "error_type": type(exc).__name__,
                "error_code": exc.error_code,
                "status_code": exc.status_code,
                "details": exc.details,
                "http_path": request.url.path,
                "http_method": request.method,
            },
        )
        return _error_response(
            request,
            status_code=exc.status_code,
            error_code=exc.error_code,
            message=exc.message,
            details=exc.details,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(  # pyright: ignore[reportUnusedFunction]
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        """Обрабатывает ошибки валидации запроса (422)."""
        logger.warning(
            "Request validation failed",
            extra={
                "http_path": request.url.path,
                "validation_errors": [
                    {
                        "loc": list(err.get("loc", [])),
                        "msg": err.get("msg"),
                        "type": err.get("type"),
                    }
                    for err in exc.errors()
                ],
            },
        )
        return _error_response(
            request,
            status_code=422,
            error_code=ErrorCode.VALIDATION_ERROR,
            message="Request validation failed",
            details={"errors": exc.errors()},
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(  # pyright: ignore[reportUnusedFunction]
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        """Обрабатывает HTTP-исключения Starlette в едином формате."""
        detail: Any = exc.detail
        message = detail if isinstance(detail, str) else "HTTP error"
        details = detail if isinstance(detail, dict) else None
        return _error_response(
            request,
            status_code=exc.status_code,
            error_code=(
                ErrorCode.NOT_FOUND_ERROR
                if exc.status_code == status.HTTP_404_NOT_FOUND
                else ErrorCode.API_ERROR
            ),
            message=message,
            details=details,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_exception(  # pyright: ignore[reportUnusedFunction]
        request: Request, exc: Exception
    ) -> JSONResponse:
        """Обрабатывает непредвиденные исключения (500)."""
        logger.error(
            "Unexpected error",
            extra={
                "error": str(exc),
                "error_type": type(exc).__name__,
                "http_path": request.url.path,
                "http_method": request.method,
            },
            exc_info=True,
        )
        return _error_response(
            request,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_code=ErrorCode.INTERNAL_ERROR,
            message="Internal server error",
            details={"error_type": type(exc).__name__},
        )


# ===== Статика и CORS =====
def mount_static_files(app: FastAPI) -> None:
    """Монтирует директорию статических файлов, если она существует."""
    static_dir = Path(get_settings().app.base_dir) / STATIC_DIR_NAME
    if static_dir.is_dir():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
        logger.debug("Static files mounted", extra={"static_dir": str(static_dir)})
    else:
        logger.warning("Static directory not found: %s", static_dir)


def configure_cors(app: FastAPI) -> None:
    """Включает CORS, если задан список разрешённых источников."""
    origins = get_settings().app.cors_origins
    if not origins:
        return
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[REQUEST_ID_HEADER, EXECUTION_TIME_HEADER],
    )


# ===== Фабрика приложения =====
def create_app() -> FastAPI:
    """
    Создаёт и настраивает экземпляр FastAPI.

    Returns:
        Настроенное приложение.
    """
    settings = get_settings()
    app = FastAPI(
        title=settings.app.project_name,
        version="0.1.0",
        description=(
            "Integration platform for two-way data exchange between "
            "Bitrix24, Telegram, WhatsApp, email, APIs and webhooks."
        ),
        docs_url=settings.app.docs_url,
        openapi_url=settings.app.openapi_url,
        openapi_tags=DOCS_TAGS,
        lifespan=lifespan,
    )
    configure_routes(app)
    configure_exception_handlers(app)
    configure_cors(app)
    mount_static_files(app)

    # Middleware добавляется последним — выполняется первым (LIFO).
    app.add_middleware(RequestContextMiddleware)
    return app


app = create_app()


# ===== Запуск сервера =====
def start_server() -> None:
    """Запускает uvicorn с настройками приложения и внешним логированием."""
    settings = get_settings()
    uvicorn.run(
        "main:app",
        host=settings.app.host,
        port=settings.app.port,
        log_config=None,
        log_level=settings.app.log_level.lower(),
        reload=settings.app.reload,
        proxy_headers=True,
        forwarded_allow_ips="*",
    )


if __name__ == "__main__":
    start_server()
