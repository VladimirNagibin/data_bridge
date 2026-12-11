# Инструкции для разработчиков и ИИ-помощника

Документ описывает контракты проекта. Следовать им обязательно: код, логи и
ошибки должны оставаться совместимыми между сервисами и версиями.

## Проект и домен

- **Название**: `data_bridge`
- **Назначение**: интеграционная платформа двустороннего обмена данными между
  Битрикс24, Telegram, WhatsApp, почтой, внешними API и вебхуками.
- **Роль сервиса**: приём входящих событий (вебхуки, опрос почты/каналов),
  нормализация в DTO, вызовы внешних API, публикация событий в RabbitMQ,
  хранение состояния синхронизации в PostgreSQL.
- **Ограничения домена**:
  - Все операции синхронизации **идемпотентны**: повторная доставка события
    не должна создавать дубликаты (уникальные ключи, upsert, дедупликация).
  - Строгая асинхронность: в `async def` нет блокирующего I/O (`requests`,
    `time.sleep`, синхронный SQLAlchemy).
  - Внешние вызовы имеют таймауты; временные ошибки повторяются с
    экспоненциальной задержкой (см. `BitrixAPIClient.call_api`).
  - Секреты никогда не попадают в логи, ответы API и репозиторий.

## Архитектура

Слоистая архитектура, зависимости — только сверху вниз:

```
api/            HTTP-слой: роутеры, зависимости FastAPI, валидация входа
  ↓
services/       бизнес-логика, оркестрация сценариев, работа с токенами
  ↓
integrations/   клиенты внешних систем (Bitrix24 и др.)
  ↓
db/             PostgreSQL, Redis, RabbitMQ: инфраструктура, без бизнес-логики
```

- `schemas/` — Pydantic DTO: валидация, преобразование Bitrix24 ↔ внутренняя
  модель, сравнение версий сущностей.
- `core/` — настройки, логирование, исключения. Не импортирует `api`,
  `services`, `integrations`.
- `dependencies/` — DI-контейнер (синглтоны клиентов, ленивая инициализация).
- `middleware/` — сквозная трассировка и access-логи.
- Нижние слои **не знают** о верхних: `db` и `integrations` не импортируют
  `services` и `api`.

## Структура проекта

```
src/
├── api/                     # FastAPI-роутеры
│   ├── health_checker.py    # liveness/readiness
│   └── v1/
│       ├── v1_router.py
│       └── bitrix24/        # OAuth: url/start/callback/check
├── core/
│   ├── __init__.py          # Settings (агрегат) + get_settings()
│   ├── logger.py            # logger, log_exception()
│   ├── logging/             # контекст, фильтры, форматтеры, Seq-хендлер
│   ├── settings/            # APP_/SEQ_/POSTGRES_/REDIS_/RABBIT_/BITRIX_/...
│   └── exceptions/          # иерархия доменных ошибок + коды
├── db/
│   ├── postgres.py          # Base, DatabaseManager, get_session()
│   ├── redis.py             # RedisManager, get_redis()
│   └── rabbit.py            # RabbitManager, publish_event()
├── dependencies/
│   └── bitrix_container.py  # DI-контейнер Bitrix24 + FastAPI Depends
├── integrations/
│   └── bitrix_services/     # HTTP, OAuth, REST API, базовый клиент сущностей
├── middleware/
│   └── request_context.py   # X-Request-ID, access-лог, тайминги
├── schemas/                 # DTO, маппинг, валидаторы Bitrix24
├── services/
│   └── token_services/      # шифрование (Fernet) и хранение токенов
├── static/, templates/      # страницы статуса и авторизации
├── migration/               # Alembic (versions/)
├── alembic.ini
└── main.py                  # create_app(), lifespan, обработчики ошибок
```

**Модели и схемы сущностей пока отсутствуют** — это следующий этап. При их
добавлении: `src/models/`, `src/repositories/`, ревизия Alembic, схемы в
`src/schemas/{entity}_schemas.py`.

## Стандарты кодирования

- **Пакетный менеджер**: только `uv`. Зависимости — `uv add`, блокировки —
  `uv lock`, запуск — `uv run`.
- **Форматирование и линтинг**: `ruff check` + `ruff format` (настройки в
  `pyproject.toml`), `mypy` (строгий режим для `src`).
- **Типизация**: современный синтаксис — `X | Y`, `list[X]`, `dict[str, Any]`,
  PEP 695 generics (`class Foo[T]`). Все функции и методы аннотированы.
- **Нейминг**: `snake_case` (переменные, функции), `PascalCase` (классы),
  `UPPER_SNAKE_CASE` (константы), `_private` для приватных членов.
- **Докстринги** — на русском, Google style: описание, Args, Returns, Raises.
  **Комментарии** — на русском, объясняют «почему», а не «что».
- **Логи и тексты исключений** — на английском.
- **Разделители** для навигации:
  - между блоками модуля — `# ===== Название =====`;
  - внутри класса — `# ----- Публичные методы -----`, `# ----- Приватные методы -----`.
- Большие методы делятся на приватные `_method_name`; сложность ветвления —
  до 20 (mccabe), иначе декомпозиция.

## Логирование (сквозное)

Единая точка: `from core.logger import logger`. Логирование настраивается при
импорте `core.logger` и **до** создания приложения.

### Формат и обязательные поля

Каждая запись — JSON в stdout (и опционально файл) + событие в Seq:

| Поле | Назначение |
| --- | --- |
| `asctime` | ISO 8601, UTC |
| `levelname` | DEBUG/INFO/WARNING/ERROR/CRITICAL |
| `name` | имя логгера |
| `module_name` | путь к файлу-источнику |
| `class_name` | класс вызывающего кода (по `co_qualname`, без `inspect.stack`) |
| `method_name` | метод/функция |
| `message` | текст |
| `request_id` / `correlation_id` | id HTTP-запроса (из `X-Request-ID`) |
| `run_id` / `job_name` | id и имя фоновой задачи (`log_run`) |
| `service`, `environment` | имя сервиса и окружение |

Дополнительные поля передаются через `extra={...}` (ключи, совпадающие с
полями `LogRecord`, автоматически переименовываются, а не роняют `emit`).

### Сквозная трассировка

1. nginx берёт входящий `X-Request-ID` или генерирует `$request_id`,
   передаёт его приложению и пишет в access-лог (`RequestId`).
2. `RequestContextMiddleware` кладёт id в `ContextVar`; все логи запроса
   получают `request_id`, а JSON-ответ — `request_id`/`execution_time`.
3. `BitrixHTTPClient` пробрасывает `X-Request-ID` в исходящие запросы.
4. События gateway и приложения в Seq содержат одинаковый `RequestId`.

### Правила

- Только `%`-форматирование: `logger.info("Deal %s updated", deal_id)`;
  f-strings в логах запрещены (правило `G`/`LOG` в ruff).
- Ожидаемые доменные ошибки: `logger.warning(..., extra={"error_code": ...})`.
- Неожиданные: `logger.exception(...)` или `log_exception(exc)`.
- Никаких секретов: фильтр маскирует поля с именами `password`, `token`,
  `secret`, `authorization`, `api_key*`, а также query-строки URL.
- Для фоновых задач: `with log_run("sync_deals"):` — появляются `run_id` и
  `job_name`.
- Seq-хендлер неблокирующий (очередь + фоновый поток), с повторами,
  circuit breaker и подсчётом потерянных событий.

## Обработка ошибок

- Все прикладные исключения наследуются от `BaseAppException`
  (`src/core/exceptions/base.py`) и задают:
  - `error_code` — машиночитаемый код из `ErrorCode`;
  - `DEFAULT_MESSAGE` — сообщение по умолчанию (английский);
  - `http_status` — HTTP-статус по умолчанию;
  - принимают `details` — структурированные данные для логов и API.
- Готовые семейства: `settings`, `database`, `redis`, `queue`, `bitrix24`,
  `bitrix24_container`, `app_token`, `schemas`, `entities`, `file`,
  `integration` (Telegram/WhatsApp/Email/Webhook).
- Импорт: `from core.exceptions import BitrixAuthError, ErrorCode`.
- Глобальные обработчики (`main.configure_exception_handlers`) приводят
  `BaseAppException`, `RequestValidationError`, `HTTPException` и любые
  исключения к единому формату:

```json
{
  "success": false,
  "error_code": "BITRIX_AUTH_ERROR",
  "message": "No valid tokens available",
  "details": {"auth_url": "https://portal.bitrix24.ru/oauth/authorize/?..."},
  "request_id": "8f3e2d1c-...",
  "timestamp": "2026-12-11T10:00:00+00:00"
}
```

- Правила:
  - не глотать исключения без логирования;
  - не терять исходную причину — `raise NewError(...) from e`;
  - не добавлять «голые» `except Exception` без `logger.exception`;
  - сообщение — по-английски, детали — в `details`, не в тексте.

## Настройки и окружение

- Только `pydantic-settings`; доступ — `get_settings()` (ленивый синглтон).
- **Не использовать `from core import settings`**: это подмодуль, а не
  экземпляр. Правильно: `from core import get_settings` →
  `get_settings().bitrix24.portal_url`.
- Префиксы: `APP_`, `SEQ_`, `POSTGRES_`, `REDIS_`, `RABBIT_`, `AUTH_`,
  `BITRIX_`, `TELEGRAM_`, `WHATSAPP_`, `EMAIL_`.
- Секреты — только в `.env` (не коммитится) или в окружении контейнера.
  `.env.example` — документация переменных без секретов.
- В production валидируются инварианты (`Settings.validate_production`):
  `APP_RELOAD=false`, `APP_LOG_LEVEL != DEBUG`, `APP_LOG_TO_FILE=false`,
  длина `AUTH_SECRET_KEY`, наличие валидного `ENCRYPTION_KEY` (Fernet).

## База данных и миграции

- SQLAlchemy 2.0 async + asyncpg; сессии — через `db.postgres.get_session()`
  (commit/rollback управляется контекстом).
- Базовый класс моделей — `db.postgres.Base` (общие поля `internal_id`,
  `created_at`, `updated_at`, `is_deleted`). Модели добавляются в `models/`
  и импортируются в `migration/env.py` автоматически.
- Миграции только через Alembic (`uv run alembic revision --autogenerate`),
  ревизии — обратимые, с осмысленными `upgrade`/`downgrade`.
- В Docker миграции выполняет отдельный сервис `data_bridge-migrations`;
  приложение стартует после его успешного завершения.
- Redis — кеш, распределённые блокировки, токены (зашифрованы Fernet и
  упакованы в base64, чтобы `decode_responses=True` не портил шифротекст).
- RabbitMQ — события интеграций; публикация через `publish_event(...)`.

## Bitrix24: авторизация и клиенты

- OAuth-поток: `GET /api/v1/bitrix24/auth/start` → портал → `.../auth/callback`
  → обмен кода на токены → шифрование → Redis.
- Токены: `TokenCipher` (Fernet) + `TokenStorage` (ключ
  `{token_type}:{user_id}:{provider}`).
- Клиенты: `BitrixHTTPClient` (транспорт) → `BitrixOAuthClient` (токены) →
  `BitrixAPIClient` (REST, повторы при `expired_token` и лимитах) →
  `BaseBitrixEntityClient` (CRUD сущностей).
- Клиенты — синглтоны в `DependencyBitrixContainer`; HTTP-соединения
  закрываются при остановке приложения.
- `redirect_uri` должен быть зарегистрирован в приложении портала и совпадать
  с `BITRIX_REDIRECT_URI` (кроме localhost — только HTTPS).

## Docker и инфраструктура

| Сервис | Роль |
| --- | --- |
| `data_bridge` | FastAPI-приложение (Python 3.14) |
| `data_bridge-migrations` | одноразовый запуск `alembic upgrade head` |
| `data_bridge-test` | pytest (профиль `test`) |
| `gateway` | nginx: единая точка входа, `/api/`, `/static/`, `/seq/` |
| `gateway-logs` | vector: access/error логи nginx → Seq |
| `db` | PostgreSQL 17 |
| `redis` | Redis 7 (пароль, AOF) |
| `rabbitmq` | RabbitMQ 4 (topic exchange `data_bridge`) |
| `seq` | Seq: приём и просмотр логов |

- `docker-compose.yml` — базовый стек; `docker-compose.override.yml` —
  локальные порты и монтирование `src/` (hot reload);
  `docker-compose.production.yml` — только готовые образы, наружу открыт
  лишь шлюз.
- Образы собираются в CI (`.github/workflows/main.yml`) и деплоятся по SSH.
- Секреты в образы не пекутся: только `env_file`/`environment`.

## Тестирование

- `pytest` + `pytest-asyncio` (режим `auto`), фикстуры — `tests/conftest.py`.
- Тесты не требуют внешних сервисов: настройки задаются переменными
  окружения, клиенты подменяются фейками (`FakeTokenStorage`, `FakeRedis`).
- Обязательные проверки для нового кода:
  - успешный сценарий;
  - доменная ошибка (правильный `error_code` и HTTP-статус);
  - граничные случаи (пустые данные, таймауты, неверные типы).
- Покрытие нового функционала — не ниже 80%; интеграционные тесты помечать
  `@pytest.mark.integration`.

## Команды

```bash
uv sync --all-groups            # установка зависимостей
uv run ruff check src tests     # линтер
uv run ruff format src tests    # форматирование
uv run mypy src                 # типы
uv run pytest                   # тесты
uv run pre-commit run --all-files
uv run alembic -c src/alembic.ini upgrade head

docker compose up -d --build    # локальный стек
docker compose --profile test run --rm data_bridge-test
docker compose logs -f data_bridge
```

## Антипаттерны (что делать нельзя)

- Синхронный I/O и `time.sleep` внутри `async def`.
- `requests` в приложении (только `httpx`); `psycopg2` вместо asyncpg.
- `print` вместо логгера; f-strings в логах; логирование токенов и payload
  с персональными данными.
- `except Exception: pass`; потеря трейсбека; ответ с сырым текстом ошибки
  внешнего сервиса.
- Хардкод URL, ключей и лимитов; чтение `os.environ` напрямую в бизнес-коде.
- Циклические импорты между слоями; импорт `services` из `db`/`integrations`.
- Изменение публичных сигнатур роутеров и `error_code` без согласования.
- Коммит `.env`, ключей, дампов БД и логов.

## Этапы развития

1. **Сделано**: каркас приложения, сквозное логирование (Seq), система
   исключений, OAuth Bitrix24, Redis/Postgres/RabbitMQ, Docker-стек, CI.
2. **Дальше**: модели и репозитории, вебхуки Bitrix24, клиенты сущностей,
   Telegram/WhatsApp/email-коннекторы, воркеры RabbitMQ, админ-API.
