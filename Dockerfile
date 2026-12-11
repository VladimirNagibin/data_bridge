# ===== data_bridge: приложение (FastAPI) =====
# Один Dockerfile — несколько целей:
#   production  — минимальный образ для деплоя (без dev-зависимостей)
#   development — с dev-инструментами и монтированием исходников
#   test        — образ для pytest (docker compose --profile test)
#   migrations  — тот же production, но команда alembic upgrade head
# ============================================================

ARG PYTHON_VERSION=3.14
ARG UV_VERSION=0.13.10

# uv-бинарник забираем отдельной стадией: BuildKit не поддерживает
# подстановку переменных в `COPY --from=<image:tag>`.
FROM ghcr.io/astral-sh/uv:${UV_VERSION} AS uv

FROM python:${PYTHON_VERSION}-slim-bookworm AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH="/app/src"

COPY --from=uv /uv /uvx /bin/

WORKDIR /app

# ---- Продакшен-зависимости ----
FROM base AS deps-prod

COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# ---- Dev-зависимости (pytest, ruff, mypy) ----
FROM base AS deps-dev

COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project

# ---- Production ----
FROM base AS production

RUN groupadd --system --gid 1001 app \
    && useradd --system --uid 1001 --gid app --create-home app

COPY --from=deps-prod --chown=app:app /app/.venv /app/.venv
COPY --chown=app:app src ./src

RUN mkdir -p /app/src/logs && chown -R app:app /app

USER app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health/health', timeout=3).read()" || exit 1

CMD ["python", "/app/src/main.py"]

# ---- Migrations ----
FROM production AS migrations

WORKDIR /app/src

CMD ["alembic", "-c", "alembic.ini", "upgrade", "head"]

# ---- Development ----
FROM base AS development

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY --from=deps-dev /app/.venv /app/.venv
COPY src ./src
COPY tests ./tests

EXPOSE 8000

CMD ["python", "/app/src/main.py"]

# ---- Tests ----
FROM base AS test

COPY --from=deps-dev /app/.venv /app/.venv
COPY pyproject.toml uv.lock ./
COPY src ./src
COPY tests ./tests

CMD ["pytest", "-q"]
