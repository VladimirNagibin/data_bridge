"""
Декораторы для клиентов Bitrix24.

``handle_bitrix_errors`` превращает непредвиденные исключения метода в
:class:`BitrixApiError`, не скрывая уже типизированные ошибки. Так
сервисный слой получает единый контракт ошибок, а трейсбек всё равно
попадает в лог.
"""

from __future__ import annotations

from functools import wraps
from typing import TYPE_CHECKING, ParamSpec, TypeVar

from core.exceptions.bitrix24 import BitrixApiError, BitrixAuthError
from core.logger import logger


if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable


P = ParamSpec("P")
R = TypeVar("R")


def handle_bitrix_errors() -> Callable[
    [Callable[P, Awaitable[R]]], Callable[P, Awaitable[R]]
]:
    """
    Оборачивает асинхронный метод клиента Bitrix24.

    Пропускает :class:`BitrixAuthError` и :class:`BitrixApiError` без
    изменений; любое другое исключение логирует и оборачивает в
    :class:`BitrixApiError` (HTTP 500).

    Returns:
        Декоратор для асинхронной функции.
    """

    def decorator(func: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
        @wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            try:
                return await func(*args, **kwargs)
            except BitrixAuthError, BitrixApiError:
                raise
            except Exception as e:
                logger.exception(
                    "Unexpected error in Bitrix24 client method",
                    extra={"provider": "bitrix24"},
                )
                raise BitrixApiError(
                    status_code=500,
                    message=f"Internal error while calling Bitrix24 API: {e}",
                ) from e

        return wrapper

    return decorator
