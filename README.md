# data_bridge

Интеграционная платформа для двустороннего обмена данными между **Битрикс24**,
**Telegram**, **WhatsApp**, **почтой**, внешними **API** и **вебхуками**.

Проект даёт готовый каркас production-уровня: асинхронное FastAPI-приложение,
OAuth-авторизацию Bitrix24 с шифрованным хранением токенов, сквозное
логирование в Seq, собственную систему исключений, PostgreSQL, Redis,
RabbitMQ, nginx-шлюз и CI/CD с деплоем на сервер.

---

## Содержание

- [Возможности](#возможности)
- [Стек](#стек)
- [Архитектура](#архитектура)
- [Быстрый старт (Docker)](#быстрый-старт-docker)
- [Локальный запуск без Docker](#локальный-запуск-без-docker)
- [Переменные окружения](#переменные-окружения)
- [Подключение Битрикс24](#подключение-битрикс24)
- [API](#api)
- [Логирование и Seq](#логирование-и-seq)
- [Система исключений](#система-исключений)
- [Тесты, линтеры, типы](#тесты-линтеры-типы)
- [Миграции](#миграции)
- [Деплой](#деплой)
- [Структура проекта](#структура-проекта)
- [Дальнейшие шаги](#дальнейшие-шаги)

---

## Возможности

- **Единая точка входа** — nginx-шлюз: `/api/`, `/static/`, `/seq/`, лендинг.
- **OAuth 2.0 Bitrix24** — авторизация портала, автоматическое обновление
  access-токена, шифрование Fernet, хранение в Redis с TTL.
- **Сквозная трассировка** — `X-Request-ID` из nginx попадает в логи
  приложения, в исходящие запросы к Bitrix24 и в Seq: один запрос видно
  целиком (gateway + приложение).
- **Продвинутое логирование** — JSON в stdout, ротация в файл (опционально),
  неблокирующая отправка в Seq пачками, повторы, circuit breaker, маскирование
  секретов, поля `class_name`/`method_name`/`request_id`/`run_id`.
- **Собственная иерархия исключений** — коды ошибок, HTTP-статусы, детали,
  единый формат ответа API, глобальные обработчики.
- **Инфраструктура** — PostgreSQL (SQLAlchemy 2.0 async + Alembic), Redis,
  RabbitMQ (topic exchange для событий интеграций).
- **Production-ready** — отдельный образ миграций, non-root пользователь,
  healthchecks, лимиты логов, CI с публикацией образов и деплоем по SSH.

## Стек

| Слой | Технологии |
| --- | --- |
| Язык | Python 3.14, `uv` |
| Web | FastAPI, Uvicorn, Jinja2 |
| Данные | PostgreSQL 17, SQLAlchemy 2.0 (asyncpg), Alembic |
| Кеш/очереди | Redis 7, RabbitMQ 4 (aio-pika) |
| HTTP-клиент | httpx |
| Логи | python-json-logger, Seq, Vector (nginx) |
| Инфраструктура | Docker Compose, nginx, GitHub Actions |

## Архитектура

```
                          ┌──────────────┐
   клиент / Bitrix24 ───▶ │   gateway    │  nginx: /api/, /static/, /seq/
   Telegram / WhatsApp    │   (nginx)    │  X-Request-ID, access-лог CLEF
                          └──────┬───────┘
                                 │
                   ┌─────────────▼─────────────┐        ┌──────────────┐
                   │        data_bridge        │ ─────▶ │     seq      │
                   │  FastAPI · DI · logging   │  logs  │  (веб-UI)    │
                   └───┬────────┬────────┬─────┘        └──────────────┘
                       │        │        │                   ▲
              ┌────────▼──┐ ┌───▼────┐ ┌─▼─────────┐         │
              │ postgres  │ │ redis  │ │ rabbitmq  │   ┌─────┴────────┐
              └───────────┘ └────────┘ └───────────┘   │ gateway-logs │
                                     ▲                 │   (vector)   │
                                     └── Bitrix24 API  └──────────────┘
```

Слои приложения: `api → services → integrations → db`, плюс `core`
(настройки, логи, исключения) и `schemas` (DTO). Подробные контракты
описаны в `AGENTS.md`.

## Быстрый старт (Docker)

```bash
git clone git@github.com:VladimirNagibin/data_bridge.git
cd data_bridge

cp .env.example .env
# Сгенерируйте ключ шифрования и секреты:
uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
openssl rand -base64 48   # AUTH_SECRET_KEY, пароли БД/Redis/RabbitMQ

docker compose up -d --build
```

Сервисы после запуска:

| Что | Адрес |
| --- | --- |
| Лендинг шлюза | http://localhost:8080/ |
| Swagger UI | http://localhost:8080/api/openapi |
| Liveness | http://localhost:8080/api/health/health |
| Readiness | http://localhost:8080/api/health/ready |
| Seq (логи) | http://localhost:8080/seq/ или http://localhost:5341 |
| Приложение напрямую | http://localhost:8000/api/health/health |
| RabbitMQ UI | http://localhost:15672 |

Проверка:

```bash
curl -s http://localhost:8080/api/health/health | jq
docker compose ps
docker compose logs -f data_bridge
```

Остановка: `docker compose down` (с удалением данных — `down -v`).

### Тесты в контейнере

```bash
docker compose --profile test run --rm data_bridge-test
```

## Локальный запуск без Docker

Нужны PostgreSQL, Redis и (опционально) RabbitMQ — проще поднять только их:

```bash
docker compose up -d db redis rabbitmq seq
export POSTGRES_HOST=localhost REDIS_HOST=localhost RABBIT_HOST=localhost
export POSTGRES_PORT=5442 REDIS_PORT=6379 RABBITMQ_HTTP_PORT=5672

uv sync --all-groups
uv run python src/main.py
```

Приложение поднимется на `http://localhost:8000` (см. `APP_HOST`/`APP_PORT`).

## Переменные окружения

Полный список с комментариями — в [`.env.example`](.env.example). Ключевые
группы (префиксы соответствуют секциям настроек):

| Группа | Префикс | Примеры |
| --- | --- | --- |
| Приложение | `APP_` | `APP_LOG_LEVEL`, `APP_RELOAD`, `APP_CORS_ORIGINS` |
| Логи | `SEQ_` | `SEQ_URL`, `SEQ_API_KEY`, `SEQ_ENVIRONMENT` |
| PostgreSQL | `POSTGRES_` | `POSTGRES_HOST`, `POSTGRES_PASSWORD`, `POSTGRES_DB` |
| Redis | `REDIS_` | `REDIS_HOST`, `REDIS_PASSWORD` |
| RabbitMQ | `RABBIT_` | `RABBIT_HOST`, `RABBIT_EXCHANGE`, `RABBIT_QUEUE` |
| Безопасность | `AUTH_` | `AUTH_SECRET_KEY` (≥ 32 символов) |
| Шифрование | — | `ENCRYPTION_KEY` (Fernet) |
| Bitrix24 | `BITRIX_` | `BITRIX_CLIENT_ID`, `BITRIX_CLIENT_SECRET`, `BITRIX_PORTAL_URL`, `BITRIX_REDIRECT_URI` |
| Telegram | `TELEGRAM_` | `TELEGRAM_BOT_TOKEN` |
| WhatsApp | `WHATSAPP_` | `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID` |
| Email | `EMAIL_` | `EMAIL_SMTP_HOST`, `EMAIL_IMAP_HOST` |

Правило: секреты живут только в `.env` (gitignored) или в окружении сервера.
В production приложение валидирует инварианты и падает при `APP_RELOAD=true`,
`APP_LOG_LEVEL=DEBUG` или отсутствии `ENCRYPTION_KEY`.

## Подключение Битрикс24

1. В портале создайте **локальное приложение** (Разработчикам → Другое →
   Локальное приложение) с правами `crm`, `imopenlines`, `tasks`, `user`.
2. Укажите redirect URI, совпадающий с `BITRIX_REDIRECT_URI`, например:
   `https://bridge.example.com/api/v1/bitrix24/auth/callback`
   (для локальной разработки допускается `http://localhost:8080/...`).
3. Заполните `.env`:
   ```dotenv
   BITRIX_CLIENT_ID=local.xxxxxxxx
   BITRIX_CLIENT_SECRET=xxxxxxxx
   BITRIX_PORTAL_URL=https://your-portal.bitrix24.ru
   BITRIX_REDIRECT_URI=https://bridge.example.com/api/v1/bitrix24/auth/callback
   ```
4. Откройте `/api/v1/bitrix24/auth/start` (или карточку на лендинге) и
   подтвердите доступ.
5. Проверьте: `GET /api/v1/bitrix24/auth/check` → `{"authorized": true}`.

Токены шифруются Fernet и хранятся в Redis:
`access_token:{user_id}:{provider}`, `refresh_token:{user_id}:{provider}`.
Access-токен обновляется автоматически; при отсутствии refresh-токена API
возвращает `BITRIX_AUTH_ERROR` с готовой ссылкой авторизации в `details`.

## API

| Метод | Путь | Назначение |
| --- | --- | --- |
| GET | `/api/health/health` | liveness |
| GET | `/api/health/ready` | readiness (PostgreSQL, Redis, RabbitMQ) |
| GET | `/api/v1/bitrix24/auth/url` | ссылка авторизации |
| GET | `/api/v1/bitrix24/auth/start` | редирект на портал |
| GET | `/api/v1/bitrix24/auth/callback` | обмен кода на токены |
| GET | `/api/v1/bitrix24/auth/check` | статус авторизации |
| GET | `/api/openapi` | Swagger UI |
| GET | `/api/openapi.json` | OpenAPI-схема |

Единый формат ошибки:

```json
{
  "success": false,
  "error_code": "BITRIX_AUTH_ERROR",
  "message": "No valid tokens available",
  "details": {"auth_url": "https://portal.bitrix24.ru/oauth/authorize/?..."},
  "request_id": "0f0f0f0f-...",
  "timestamp": "2026-12-11T10:00:00+00:00"
}
```

## Логирование и Seq

Три источника, один получатель:

1. **Приложение** — JSON в stdout, опционально файл с ротацией и отправка в
   Seq (`/api/events/raw`, CLEF). Отправка неблокирующая: очередь + фоновый
   поток, батчи, повторы с экспоненциальной задержкой, circuit breaker.
2. **nginx (gateway)** — access-лог сразу в CLEF, плюс `error.log`;
   **vector** доставляет оба потока в Seq.
3. **Библиотеки** — `uvicorn.error` идёт в общий поток, `uvicorn.access`
   отключён (его заменяет middleware и nginx).

Каждая запись содержит `service`, `environment`, `module_name`,
`class_name`, `method_name`, а для запросов — `request_id`/`correlation_id`:

```json
{
  "asctime": "2026-12-11T10:15:32+00:00",
  "levelname": "INFO",
  "name": "data_bridge",
  "module_name": "/app/src/integrations/bitrix_services/bitrix_http_client.py",
  "class_name": "BitrixHTTPClient",
  "method_name": "_request",
  "message": "Bitrix24 HTTP response",
  "http_status": 200,
  "request_id": "a4b1c9d2-...",
  "service": "data_bridge",
  "environment": "production"
}
```

Проверка сквозной трассировки:

```bash
curl -s -H "X-Request-ID: my-trace-1" http://localhost:8080/api/health/health
# В Seq: события gateway и data_bridge с RequestId = my-trace-1
```

Секреты маскируются автоматически: поля `password`, `passwd`, `secret`,
`token`, `authorization`, `api_key`, `client_secret` и query-строки URL
заменяются на `[REDACTED]` / `redacted`.

## Система исключений

`BaseAppException` — общий предок всех прикладных ошибок. Каждый класс
задаёт код (`ErrorCode`), сообщение по умолчанию и HTTP-статус.

```
BaseAppException
├── SettingsError            → InvalidSettingsValueError, SettingsLoadError, ProductionSettingsError
├── DatabaseError            → DatabaseConnectionError, DatabaseLoadError
├── RedisManagerError        → Connection / Auth / NotInitialized / Timeout
├── QueueError               → Connection / NotInitialized / Publish / Consume
├── Bitrix24Error
│   ├── BitrixValidationError → BitrixParseError, BitrixTypeError
│   ├── BitrixAuthError
│   └── BitrixApiError
├── BitrixContainerError     → Init, EntityClientInit
├── TokenStorageError        → StorageConnection, TokenSave, TokenDelete, InvalidTokenType
├── CipherError              → Encryption, Decryption, InvalidToken, Configuration
├── SchemaError              → Validation, Comparison, Pagination, NegativeValue
├── EntityError              → NotFound, Conflict, Validation
├── FileError                → Missing, Empty, TooLarge, TypeNotSupported, Upload, Download
└── IntegrationError         → Telegram*, WhatsApp*, Email*, Webhook*, RateLimit, Timeout
```

Использование:

```python
from core.exceptions import BitrixApiError, ErrorCode

raise BitrixApiError(
    status_code=404,
    error="ERROR_NOT_FOUND",
    error_description="Deal not found",
)

try:
    await client.call_api("crm.deal.get", {"id": deal_id})
except BitrixApiError as exc:
    logger.warning("Bitrix24 call failed", extra={"error_code": exc.error_code})
    raise
```

Глобальные обработчики в `main.py` приводят к единому JSON-ответу любые
исключения (включая ошибки валидации и 404), добавляют `X-Request-ID` и
логируют структурированные поля.

## Тесты, линтеры, типы

```bash
uv run pytest                       # все тесты
uv run pytest --cov=src             # с покрытием
uv run ruff check src tests         # линтер
uv run ruff format --check src tests
uv run mypy src                     # строгая типизация
uv run pre-commit run --all-files   # хуки (ruff, mypy, bandit, секреты)
```

Тесты не требуют внешних сервисов: настройки задаются через переменные
окружения, Redis и хранилище токенов подменяются фейками.

## Миграции

```bash
uv run alembic -c src/alembic.ini revision --autogenerate -m "add deals"
uv run alembic -c src/alembic.ini upgrade head
uv run alembic -c src/alembic.ini downgrade -1
```

В Docker миграции выполняет сервис `data_bridge-migrations`; приложение
стартует после его успешного завершения (`service_completed_successfully`).

## Деплой

1. На сервере: клонируйте репозиторий (или только compose-файл), создайте
   `.env` с production-значениями (`APP_RELOAD=false`, `APP_LOG_LEVEL=INFO`,
   `APP_LOG_TO_FILE=false`).
2. CI публикует образы `data_bridge`, `data_bridge_gateway`,
   `data_bridge_gateway_logs` в Docker Hub при пуше в `main`.
3. Job `deploy` копирует `docker-compose.production.yml` и выполняет
   `docker compose pull && up -d --remove-orphans` по SSH.

Секреты GitHub Actions: `DOCKER_USERNAME`, `DOCKER_PASSWORD`, `HOST`, `USER`,
`SSH_KEY`, `SSH_PASSPHRASE`.

Ручной деплой:

```bash
docker compose -f docker-compose.production.yml pull
docker compose -f docker-compose.production.yml up -d --remove-orphans
```

## Структура проекта

```
data_bridge/
├── src/
│   ├── api/                 # роутеры: health, bitrix24 auth
│   ├── core/                # настройки, логирование, исключения
│   ├── db/                  # postgres, redis, rabbitmq
│   ├── dependencies/        # DI-контейнер Bitrix24
│   ├── integrations/        # bitrix_services
│   ├── middleware/          # request context + access-лог
│   ├── schemas/             # DTO, маппинг, валидаторы
│   ├── services/            # token_services
│   ├── templates/, static/
│   ├── migration/           # Alembic
│   └── main.py
├── tests/
├── infra/                   # nginx, vector, index.html, Dockerfile образов
├── .github/workflows/main.yml
├── Dockerfile               # production / development / test / migrations
├── docker-compose.yml           # базовый стек
├── docker-compose.override.yml  # локальная разработка
├── docker-compose.production.yml
├── .env.example
└── AGENTS.md                # контракты и правила для разработки
```

## Дальнейшие шаги

- Модели SQLAlchemy и репозитории (сделки, контакты, товары, пользователи).
- Входящие вебхуки Bitrix24 (проверка подписи, дедупликация событий).
- Клиенты сущностей поверх `BaseBitrixEntityClient`.
- Коннекторы Telegram/WhatsApp/email и воркеры RabbitMQ.
- Административный API и панель мониторинга синхронизаций.
