"""
Хендлер Seq: неблокирующая отправка логов пачками.

``emit`` только форматирует запись и кладёт её в очередь; фоновый поток
накапливает события и отправляет их в ``/api/events/raw``. Это защищает
event loop и не создаёт deadlock при недоступном Seq.

Отказоустойчивость:
- повторы временных ошибок (сеть, 429, 5xx) с экспоненциальной задержкой
  и учётом ``Retry-After``;
- circuit breaker после серии неудачных пачек (cooldown растёт до
  ``SEQ_CIRCUIT_MAX_COOLDOWN_SECONDS``), чтобы не тратить время на
  заведомо недоступный сервер;
- ограниченная очередь с подсчётом потерянных событий;
- внутренний stderr-логгер без propagate — ошибки отправки не рекурсируют.
"""

from __future__ import annotations

import json
import logging
import queue
import sys
import threading
import time
from datetime import UTC, datetime
from typing import Any

import httpx

from .formatters import SeqClefFormatter


# ===== Константы настройки =====
SEQ_BATCH_SIZE = 50
SEQ_AUTO_FLUSH_INTERVAL = 2.0
SEQ_TIMEOUT = 5.0
SEQ_QUEUE_MAXSIZE = 2000
SEQ_MAX_RETRIES = 3
SEQ_RETRY_BASE_DELAY_SECONDS = 0.5
SEQ_RETRY_MAX_DELAY_SECONDS = 10.0
SEQ_RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})
SEQ_MAX_FAILURES = 3
SEQ_CIRCUIT_COOLDOWN_SECONDS = 30.0
SEQ_CIRCUIT_MAX_COOLDOWN_SECONDS = 300.0
SEQ_WORKER_JOIN_TIMEOUT = 3.0
SEQ_ENDPOINT = "/api/events/raw"

_SEQ_STOP = object()


def _create_seq_internal_logger() -> logging.Logger:
    """
    Создаёт изолированный логгер для ошибок Seq-хендлера.

    Не пропагирует в root, чтобы исключить рекурсию и deadlock при сбоях.
    """
    internal_logger = logging.getLogger(f"{__name__}.SeqJsonHandler")
    internal_logger.propagate = False
    internal_logger.setLevel(logging.WARNING)
    if not internal_logger.handlers:
        stderr_handler = logging.StreamHandler(sys.stderr)
        stderr_handler.setFormatter(
            logging.Formatter(
                "%(asctime)s %(levelname)s %(name)s %(message)s",
                datefmt="%Y-%m-%dT%H:%M:%S",
            )
        )
        internal_logger.addHandler(stderr_handler)
    return internal_logger


def _parse_retry_after(value: str | None) -> float | None:
    """Возвращает задержку из заголовка ``Retry-After`` (только секунды)."""
    if not value:
        return None
    try:
        delay = float(value)
    except ValueError:
        # Формат HTTP-date не поддерживаем — используем экспоненциальную задержку.
        return None
    return delay if delay >= 0 else None


class SeqJsonHandler(logging.Handler):
    """Отправляет логи в Seq через HTTP API без блокировки вызывающего потока."""

    def __init__(
        self,
        server_url: str,
        api_key: str = "",
        batch_size: int = SEQ_BATCH_SIZE,
        auto_flush_interval: float = SEQ_AUTO_FLUSH_INTERVAL,
        queue_maxsize: int = SEQ_QUEUE_MAXSIZE,
    ) -> None:
        """
        Args:
            server_url: Базовый URL Seq (например ``http://seq:80``).
            api_key: API-ключ Seq (опционально).
            batch_size: Количество событий в одной пачке.
            auto_flush_interval: Максимальное время (сек) между отправками.
            queue_maxsize: Максимальный размер очереди событий.
        """
        super().__init__()
        self.server_url = server_url.rstrip("/")
        self.api_key = api_key
        self.batch_size = max(1, batch_size)
        self.auto_flush_interval = auto_flush_interval
        self._queue: queue.Queue[str | object] = queue.Queue(maxsize=queue_maxsize)
        self._logger = _create_seq_internal_logger()
        self._client = httpx.Client(timeout=SEQ_TIMEOUT)
        self._fail_count = 0
        self._circuit_trips = 0
        self._circuit_open_until = 0.0
        self._dropped_count = 0
        self._stats_lock = threading.Lock()
        self._closing = threading.Event()
        self._worker = threading.Thread(
            target=self._worker_loop,
            name="seq-log-sender",
            daemon=True,
        )
        self._worker.start()

    # ----- Публичные методы -----

    def emit(self, record: logging.LogRecord) -> None:
        """Форматирует запись и ставит её в очередь без сетевого I/O."""
        if self._closing.is_set():
            return
        try:
            if self._is_circuit_open():
                self._increment_dropped(1)
                return
            self._queue.put_nowait(self.format(record))
        except queue.Full:
            dropped = self._increment_dropped(1)
            if dropped == 1 or dropped % 100 == 0:
                self._logger.warning("Seq queue full, dropped %d events", dropped)
        except (ValueError, TypeError, AttributeError) as e:
            self._logger.error("Error formatting record: %s", e, exc_info=True)
            self.handleError(record)
        except Exception as e:
            self._logger.error(
                "Unexpected error formatting record: %s", e, exc_info=True
            )
            self.handleError(record)

    def flush(self) -> None:
        """Дожидается опустошения очереди (без остановки воркера)."""
        if self._closing.is_set():
            return
        deadline = time.monotonic() + SEQ_WORKER_JOIN_TIMEOUT
        while not self._queue.empty() and time.monotonic() < deadline:
            time.sleep(0.05)

    def close(self) -> None:
        """Останавливает воркер, отправляет остатки и закрывает HTTP-клиент."""
        if self._closing.is_set():
            super().close()
            return
        self._closing.set()
        try:
            try:
                self._queue.put(_SEQ_STOP, timeout=1.0)
            except queue.Full:
                self._logger.warning("Seq queue full during close, stop signal skipped")
            self._worker.join(timeout=SEQ_WORKER_JOIN_TIMEOUT)
            if self._worker.is_alive():
                # Воркер — daemon-поток: не закрываем клиент под ним, иначе
                # он получит RuntimeError; ОС освободит сокеты при выходе.
                self._logger.debug(
                    "Seq worker did not stop in time, HTTP client left open"
                )
            else:
                self._client.close()
            if self._dropped_count:
                self._logger.warning(
                    "Seq handler closed with %d dropped events",
                    self._dropped_count,
                )
        finally:
            super().close()

    # ----- Приватные методы -----

    def _worker_loop(self) -> None:
        """Фоновый цикл: накопление батча и отправка в Seq."""
        batch: list[str] = []
        last_flush = time.monotonic()
        while True:
            timeout = max(
                0.05, self.auto_flush_interval - (time.monotonic() - last_flush)
            )
            try:
                item = self._queue.get(timeout=timeout)
            except queue.Empty:
                if batch:
                    self._send_batch(batch)
                    batch = []
                    last_flush = time.monotonic()
                continue

            if item is _SEQ_STOP:
                if batch:
                    self._send_batch(batch)
                # Дочитываем остаток очереди без ожидания новых событий.
                while True:
                    try:
                        leftover = self._queue.get_nowait()
                    except queue.Empty:
                        break
                    if leftover is _SEQ_STOP:
                        continue
                    batch.append(str(leftover))
                    if len(batch) >= self.batch_size:
                        self._send_batch(batch)
                        batch = []
                if batch:
                    self._send_batch(batch)
                return

            batch.append(str(item))
            if len(batch) >= self.batch_size:
                self._send_batch(batch)
                batch = []
                last_flush = time.monotonic()

    def _send_batch(self, batch: list[str]) -> None:
        """Отправляет пачку событий в Seq. Вызывается только из воркера."""
        if not batch:
            return
        if self._is_circuit_open():
            self._increment_dropped(len(batch))
            return

        events = self._parse_events(batch)
        if not events:
            return

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["X-Seq-ApiKey"] = self.api_key

        last_error = ""
        for attempt in range(SEQ_MAX_RETRIES + 1):
            retry_after: float | None = None
            try:
                response = self._client.post(
                    f"{self.server_url}{SEQ_ENDPOINT}",
                    json={"Events": events},
                    headers=headers,
                )
            except (httpx.ConnectError, httpx.TimeoutException) as e:
                last_error = f"network error: {e}"
            except RuntimeError as e:
                # Клиент закрыт во время остановки процесса — прекращаем отправку.
                last_error = f"client closed: {e}"
                self._register_failure(len(events))
                return
            except httpx.RequestError as e:
                # Ошибка формирования запроса — повтор не поможет.
                self._logger.exception("Request error sending to Seq")
                last_error = str(e)
                self._register_failure(len(events))
                return
            except ValueError, TypeError:
                self._logger.exception("Data error sending to Seq")
                self._register_failure(len(events))
                return
            except Exception:
                self._logger.exception("Unexpected error sending to Seq")
                self._register_failure(len(events))
                return
            else:
                if response.status_code < 400:
                    self._register_success()
                    return
                last_error = f"HTTP {response.status_code}: {response.text[:200]}"
                if response.status_code not in SEQ_RETRYABLE_STATUS_CODES:
                    self._logger.error("Seq rejected events batch: %s", last_error)
                    self._register_failure(len(events))
                    return
                retry_after = _parse_retry_after(response.headers.get("Retry-After"))

            if attempt == SEQ_MAX_RETRIES:
                break
            delay = min(
                retry_after
                if retry_after is not None
                else SEQ_RETRY_BASE_DELAY_SECONDS * 2**attempt,
                SEQ_RETRY_MAX_DELAY_SECONDS,
            )
            # При остановке не ждём: wait вернёт True и повторы прекратятся.
            if self._closing.wait(delay):
                break

        self._logger.error(
            "Failed to send %d events to Seq: %s", len(events), last_error
        )
        self._register_failure(len(events))

    def _parse_events(self, batch: list[str]) -> list[dict[str, Any]]:
        """Разбирает отформатированные события и отбрасывает некорректные."""
        events: list[dict[str, Any]] = []
        for event_str in batch:
            try:
                event = json.loads(event_str)
            except json.JSONDecodeError:
                self._logger.error(
                    "JSON parse error for Seq event: %s",
                    event_str[:100],
                    exc_info=True,
                )
                continue
            if "Timestamp" in event and "MessageTemplate" in event:
                events.append(event)
            else:
                self._logger.warning("Invalid Seq event skipped: %s", event_str[:100])
        return events

    def _is_circuit_open(self) -> bool:
        """True, пока circuit breaker запрещает отправку."""
        return time.monotonic() < self._circuit_open_until

    def _increment_dropped(self, count: int) -> int:
        """Потокобезопасно увеличивает счётчик потерянных событий."""
        with self._stats_lock:
            self._dropped_count += count
            return self._dropped_count

    def _register_success(self) -> None:
        """Сбрасывает счётчики ошибок после успешной отправки."""
        self._fail_count = 0
        self._circuit_trips = 0
        self._circuit_open_until = 0.0

    def _register_failure(self, lost_events: int) -> None:
        """
        Учитывает потерянную пачку и открывает circuit breaker
        с экспоненциально растущим временем после серии ошибок.
        """
        self._increment_dropped(lost_events)
        self._fail_count += 1
        if self._fail_count < SEQ_MAX_FAILURES:
            return
        cooldown = min(
            SEQ_CIRCUIT_COOLDOWN_SECONDS * 2**self._circuit_trips,
            SEQ_CIRCUIT_MAX_COOLDOWN_SECONDS,
        )
        self._circuit_trips += 1
        self._circuit_open_until = time.monotonic() + cooldown
        self._logger.warning(
            "Seq circuit open for %.0fs after %d failures",
            cooldown,
            self._fail_count,
        )
        self._fail_count = 0


def utc_now_iso() -> str:
    """Возвращает текущее время в ISO 8601 (UTC) — для метрик и логов."""
    return datetime.now(tz=UTC).isoformat(timespec="milliseconds")


__all__ = ["SeqClefFormatter", "SeqJsonHandler", "utc_now_iso"]
