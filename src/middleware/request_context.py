"""
Middleware контекста запроса.

Отвечает за сквозную трассировку и access-логи:
- принимает ``X-Request-ID`` от nginx (или генерирует новый);
- кладёт request_id в ContextVar — его подхватит каждый лог;
- логирует завершение запроса с методом, путём, статусом и длительностью;
- возвращает ``X-Request-ID`` и ``X-Execution-Time-Ms`` в заголовках и
  дублирует их в JSON-конверте ответа (``request_id``, ``execution_time``).

Записи о запросах уходят в Seq вместе с остальными логами, поэтому
события gateway и приложения связываются одним RequestId.
"""

from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from core.logger import logger
from core.logging.context import bind_log_context, new_id, reset_log_context


if TYPE_CHECKING:
    from fastapi import Request
    from starlette.middleware.base import RequestResponseEndpoint


REQUEST_ID_HEADER = "X-Request-ID"
EXECUTION_TIME_HEADER = "X-Execution-Time-Ms"
#: Пути, которые не логируются как запросы (health-check, статика).
SILENT_PATH_PREFIXES: tuple[str, ...] = ("/api/health", "/static")
#: JSON-конверты крупнее лимита не модифицируются (например, OpenAPI).
JSON_ENVELOPE_LIMIT = 64 * 1024


async def _inject_request_meta(
    response: Response,
    request_id: str,
    duration_ms: float,
) -> Response:
    """
    Добавляет ``request_id`` и ``execution_time`` в JSON-конверт ответа.

    Модифицируются только небольшие JSON-объекты с полем ``success``
    (контракт ``SuccessResponse``/``ErrorResponse``). Остальные ответы
    (файлы, OpenAPI, стримы) возвращаются без изменений.
    """
    content_type = response.headers.get("content-type", "")
    if not content_type.startswith("application/json"):
        return response

    body_iterator = getattr(response, "body_iterator", None)
    if body_iterator is None:
        return response

    chunks: list[bytes] = []
    async for chunk in body_iterator:
        chunks.append(chunk)
    body = b"".join(chunks)

    if len(body) > JSON_ENVELOPE_LIMIT:
        return _rebuild(response, body)

    try:
        payload = json.loads(body)
    except ValueError, UnicodeDecodeError:
        return _rebuild(response, body)

    if not isinstance(payload, dict) or "success" not in payload:
        return _rebuild(response, body)

    payload["request_id"] = payload.get("request_id") or request_id
    payload["execution_time"] = payload.get("execution_time") or duration_ms
    return _rebuild(
        response,
        json.dumps(payload, ensure_ascii=False).encode(),
    )


def _rebuild(response: Response, body: bytes) -> Response:
    """Собирает ответ заново с новым телом и без устаревшего Content-Length."""
    headers = dict(response.headers)
    headers.pop("content-length", None)
    return Response(
        content=body,
        status_code=response.status_code,
        headers=headers,
        media_type=response.media_type,
        background=response.background,
    )


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Прокидывает request_id и пишет access-лог запроса."""

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        request_id = request.headers.get(REQUEST_ID_HEADER) or new_id()
        request.state.request_id = request_id
        tokens = bind_log_context(request_id=request_id)
        started = time.perf_counter()

        try:
            response = await call_next(request)
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            response = await _inject_request_meta(response, request_id, duration_ms)
            response.headers[REQUEST_ID_HEADER] = request_id
            response.headers[EXECUTION_TIME_HEADER] = str(duration_ms)
            if not request.url.path.startswith(SILENT_PATH_PREFIXES):
                logger.info(
                    "Request finished",
                    extra={
                        "http_method": request.method,
                        "http_path": request.url.path,
                        "http_status": response.status_code,
                        "duration_ms": duration_ms,
                        "client_ip": (request.client.host if request.client else None),
                    },
                )
            return response  # noqa: TRY300 - логирование завершения внутри блока
        except Exception:
            logger.exception(
                "Request failed",
                extra={
                    "http_method": request.method,
                    "http_path": request.url.path,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                },
            )
            raise
        finally:
            reset_log_context(tokens)
