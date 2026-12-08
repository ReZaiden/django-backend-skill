# Docker & Docker Compose Production Templates

## 1. `.dockerignore`

```text
.git
.gitignore
.venv
.envs
*.env
.env.*
.pytest_cache
.ruff_cache
.coverage
htmlcov
__pycache__
*.py[cod]
media
staticfiles
docker-compose*.yml
.pre-commit-config.yaml
README.md
```

---

## 2. `docker/entrypoint.sh`

```sh
#!/usr/bin/env sh
set -eu

exec "$@"
```

Make sure `entrypoint.sh` uses LF line endings (`\n`) and executable permissions (`chmod +x docker/entrypoint.sh`).

---

## 3. `docker/Dockerfile.prod` (Multi-Stage `uv` Build)

```dockerfile
# syntax=docker/dockerfile:1.7

FROM python:3.12-slim-bookworm AS builder

COPY --from=ghcr.io/astral-sh/uv:0.6 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0

WORKDIR /app

RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-install-project --no-dev

COPY . /app

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev


FROM python:3.12-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin app

WORKDIR /app

COPY --from=builder --chown=app:app /app /app

RUN mkdir -p /app/staticfiles /app/media \
    && chown -R app:app /app/staticfiles /app/media \
    && chmod +x /app/docker/entrypoint.sh

USER app

EXPOSE 8000

ENTRYPOINT ["/app/docker/entrypoint.sh"]
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "4", "--worker-tmp-dir", "/dev/shm", "--timeout", "60", "--graceful-timeout", "30", "--max-requests", "1000", "--max-requests-jitter", "100"]
```

---

## 4. `docker/Dockerfile.local`

```dockerfile
# syntax=docker/dockerfile:1.7

FROM python:3.12-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.6 /uv /uvx /bin/

ENV UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

COPY pyproject.toml uv.lock /app/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project

COPY . /app
RUN chmod +x /app/docker/entrypoint.sh

ENTRYPOINT ["/app/docker/entrypoint.sh"]
```

---

## 5. `docker-compose.yml` (Base Topology)

Always set a unique `name: <project-slug>` so projects living in folders named `backend/` never collide on volumes like `backend_postgres_data`:

```yaml
name: project-backend

services:
  db:
    image: postgres:16-alpine
    volumes:
      - postgres_data:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U $$POSTGRES_USER -d $$POSTGRES_DB"]
      interval: 5s
      timeout: 5s
      retries: 10
    networks:
      - backend

  redis:
    image: redis:7-alpine
    command: ["redis-server", "--appendonly", "yes"]
    volumes:
      - redis_data:/data
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 5s
      timeout: 3s
      retries: 10
    networks:
      - backend

  migrate:
    build:
      context: .
      dockerfile: docker/Dockerfile.local
    command: >
      sh -c "python manage.py migrate --noinput &&
             python manage.py setup_periodic_tasks"
    depends_on:
      db:
        condition: service_healthy
      redis:
        condition: service_healthy
    restart: "no"
    networks:
      - backend

  web:
    build:
      context: .
      dockerfile: docker/Dockerfile.local
    depends_on:
      migrate:
        condition: service_completed_successfully
    healthcheck:
      test:
        [
          "CMD",
          "python",
          "-c",
          "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/', timeout=2)",
        ]
      interval: 15s
      timeout: 5s
      retries: 5
      start_period: 15s
    networks:
      - backend

  celery_worker_default:
    build:
      context: .
      dockerfile: docker/Dockerfile.local
    command: >
      celery -A config worker
      -Q default,high_priority
      -l INFO
      --concurrency=4
      --max-tasks-per-child=50
    depends_on:
      migrate:
        condition: service_completed_successfully
    healthcheck:
      test: ["CMD-SHELL", "celery -A config inspect ping -d celery@$$HOSTNAME || exit 1"]
      interval: 30s
      timeout: 10s
      retries: 3
      start_period: 20s
    networks:
      - backend

  celery_worker_heavy:
    build:
      context: .
      dockerfile: docker/Dockerfile.local
    command: >
      celery -A config worker
      -Q heavy
      -l INFO
      --concurrency=2
      --max-tasks-per-child=20
    depends_on:
      migrate:
        condition: service_completed_successfully
    healthcheck:
      test: ["CMD-SHELL", "celery -A config inspect ping -d celery@$$HOSTNAME || exit 1"]
      interval: 30s
      timeout: 10s
      retries: 3
      start_period: 20s
    networks:
      - backend

  celery_beat:
    build:
      context: .
      dockerfile: docker/Dockerfile.local
    # Never scale celery_beat > 1 replica
    command: celery -A config beat -l INFO
    depends_on:
      migrate:
        condition: service_completed_successfully
    networks:
      - backend

volumes:
  postgres_data:
  redis_data:

networks:
  backend:
    driver: bridge
```

---

## 6. `docker-compose.override.yml` (Local Development)

```yaml
services:
  db:
    env_file: [.envs/.local/.env]
    ports:
      - "5432:5432"

  redis:
    ports:
      - "6379:6379"

  migrate:
    env_file: [.envs/.local/.env]
    volumes:
      - .:/app
      - /app/.venv

  web:
    env_file: [.envs/.local/.env]
    command: python manage.py runserver 0.0.0.0:8000
    volumes:
      - .:/app
      - /app/.venv
    ports:
      - "8000:8000"

  celery_worker_default:
    env_file: [.envs/.local/.env]
    volumes:
      - .:/app
      - /app/.venv

  celery_worker_heavy:
    env_file: [.envs/.local/.env]
    volumes:
      - .:/app
      - /app/.venv

  celery_beat:
    env_file: [.envs/.local/.env]
    volumes:
      - .:/app
      - /app/.venv
```

---

## 7. `docker-compose.prod.yml` (Production Hardening)

Run in production via `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d`:

```yaml
x-prod-logging: &prod-logging
  driver: "json-file"
  options:
    max-size: "10m"
    max-file: "5"

x-prod-hardening: &prod-hardening
  env_file: [.envs/.prod/.env]
  restart: unless-stopped
  security_opt:
    - no-new-privileges:true
  logging: *prod-logging

services:
  db:
    env_file: [.envs/.prod/.env]
    restart: unless-stopped
    logging: *prod-logging

  redis:
    restart: unless-stopped
    logging: *prod-logging

  migrate:
    <<: *prod-hardening
    restart: "no"
    build:
      context: .
      dockerfile: docker/Dockerfile.prod
    environment:
      DJANGO_SETTINGS_MODULE: config.django.production

  web:
    <<: *prod-hardening
    build:
      context: .
      dockerfile: docker/Dockerfile.prod
    environment:
      DJANGO_SETTINGS_MODULE: config.django.production
    command: >
      sh -c "python manage.py collectstatic --noinput &&
             exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 4 --worker-tmp-dir /dev/shm --timeout 60 --graceful-timeout 30 --max-requests 1000 --max-requests-jitter 100"
    ports:
      - "127.0.0.1:8000:8000"
    volumes:
      - static_volume:/app/staticfiles
    mem_limit: 1g

  celery_worker_default:
    <<: *prod-hardening
    build:
      context: .
      dockerfile: docker/Dockerfile.prod
    environment:
      DJANGO_SETTINGS_MODULE: config.django.production
    mem_limit: 1g

  celery_worker_heavy:
    <<: *prod-hardening
    build:
      context: .
      dockerfile: docker/Dockerfile.prod
    environment:
      DJANGO_SETTINGS_MODULE: config.django.production
    mem_limit: 2g

  celery_beat:
    <<: *prod-hardening
    build:
      context: .
      dockerfile: docker/Dockerfile.prod
    environment:
      DJANGO_SETTINGS_MODULE: config.django.production
    mem_limit: 512m

volumes:
  static_volume:
```

> Reverse proxy note: Bind `web` to `127.0.0.1:8000:8000` when Nginx/Caddy terminates TLS on the host, or remove `ports:` completely when the proxy shares a Docker network. Never expose `db` or `redis` ports in `docker-compose.prod.yml`.

---

## 8. Conditional Local Object Storage (`minio` + `minio_init`)

Include these services in `docker-compose.yml` / `docker-compose.override.yml` only when `USE_S3_STORAGE=True` is selected for local S3 testing (paired with `PublicEndpointS3Storage` and `S3_PUBLIC_ENDPOINT_URL=http://127.0.0.1:9000`):

```yaml
services:
  minio:
    image: minio/minio:RELEASE.2025-02-07T23-21-09Z
    command: server /data --console-address ":9001"
    env_file: [.envs/.local/.env]
    ports:
      - "9000:9000"
      - "9001:9001"
    volumes:
      - minio_data:/data
    healthcheck:
      test: ["CMD", "mc", "ready", "local"]
      interval: 5s
      timeout: 5s
      retries: 10
    networks:
      - backend

  minio_init:
    image: minio/mc:RELEASE.2025-02-04T04-57-58Z
    depends_on:
      minio:
        condition: service_healthy
    env_file: [.envs/.local/.env]
    entrypoint: >
      /bin/sh -c "
      mc alias set local http://minio:9000 $$S3_ACCESS_KEY $$S3_SECRET_KEY &&
      mc mb --ignore-existing local/$$S3_BUCKET_NAME
      "
    restart: "no"
    networks:
      - backend

volumes:
  minio_data:
```
