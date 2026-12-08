---
name: django-project-bootstrap
description: >-
  Bootstrap a new production-grade Django 5.1+ and DRF backend using modular
  config/ settings (HackSoftware layout), uv, pyproject.toml (Ruff, Pyright,
  pytest-django), apps/core foundation, email-based custom User with JWT,
  Docker multi-env setup, and GitHub Actions CI. Use when creating a new
  Django repository or initializing project-wide infrastructure and tooling.
---

# Django Project Bootstrap

Set up a clean, uniform Django + DRF backend foundation from day one so every domain app immediately plugs into strict layering, static typing, and automated quality gates.

## Target Repository Layout

```text
project-backend/
├── .envs/
│   ├── .local/
│   │   ├── .env                  # Git-ignored local secrets
│   │   └── .env.example          # Committed local env template
│   └── .prod/
│       ├── .env                  # Git-ignored production secrets
│       └── .env.example          # Committed production env template
├── .github/workflows/ci.yml      # Ruff, Pyright, migration check, pytest
├── .gitattributes                # Enforce LF line endings for *.sh scripts
├── .pre-commit-config.yaml       # Ruff lint + format hooks
├── .python-version               # Pinned Python version (e.g. 3.12)
├── docker/
│   ├── Dockerfile.local
│   ├── Dockerfile.prod
│   └── entrypoint.sh
├── .dockerignore
├── docker-compose.yml
├── docker-compose.override.yml
├── docker-compose.prod.yml
├── config/
│   ├── __init__.py               # Exports celery_app on startup
│   ├── celery.py
│   ├── env.py                    # Shared django-environ instance & BASE_DIR
│   ├── urls.py                   # /health/, /ready/, OpenAPI schema, versioned APIs
│   ├── wsgi.py
│   ├── django/
│   │   ├── __init__.py
│   │   ├── base.py               # Core settings + imports config.settings.*
│   │   ├── local.py
│   │   ├── production.py
│   │   └── test.py
│   └── settings/
│       ├── __init__.py
│       ├── cache.py
│       ├── celery.py
│       ├── cors.py
│       ├── drf.py
│       ├── email.py
│       ├── logging.py
│       └── storage.py            # Feature-flagged S3/MinIO via STORAGES
├── apps/
│   ├── __init__.py
│   ├── core/                     # Domain-agnostic base classes & infrastructure
│   └── users/                    # Email-based User + JWT auth
├── manage.py
├── pyproject.toml
├── uv.lock
└── README.md
```

## Bootstrap Decision Matrix (Confirm Before Generating)

Keep the core baseline (`config/`, `apps/core`, Docker/Compose + `.gitattributes`, `.pre-commit-config.yaml`, `ruff`/`pyright`/`pytest`) enabled on every new project unless explicitly opted out, and select the project's profile across these four axes:

| Axis | Default | Alternatives |
| :--- | :--- | :--- |
| **Auth (`apps/users`)** | Email + `simplejwt` | Custom (OTP / Session / OAuth) / None |
| **Async Jobs** | Deferred (no Celery yet) | Celery + `django-celery-beat` |
| **Object Storage** | Local `FileSystemStorage` | S3 / Local MinIO (`PublicEndpointS3Storage`) |
| **Observability & CI** | JSON Logs + GitHub Actions | + `sentry-sdk[django,celery]` / GitLab CI / None |

## Bootstrap Workflow

> **Required Baseline vs Conditional Modules:** Include the full baseline (`pyproject.toml`, `.python-version`, `.gitattributes`, `.pre-commit-config.yaml`, `.envs/.{local,prod}/.env.example`, modular `config/`, `apps/core` + tests, `apps/users` + tests when auth is enabled, `docker/`, `.dockerignore`, `docker-compose*.yml`, CI when selected, `conftest.py`, `README.md`) on **every new project**—even when a prompt asks for a "simple" project—unless the user explicitly opts out. Add `config/celery.py` + `config/settings/celery.py` + Celery worker/beat services, `config/settings/storage.py` (`PublicEndpointS3Storage`), `config/settings/sentry.py`, and `config/settings/email.py` according to the matrix above.

1. **Initialize environment & tooling**:
   Pin Python `>=3.12` in `.python-version`, initialize `uv`, and configure `pyproject.toml` (runtime deps, `dev` dependency group, `ruff`, `pyright`, `pytest`) plus `.pre-commit-config.yaml`.
   See [references/tooling-docker-ci.md](./references/tooling-docker-ci.md).

2. **Scaffold modular `config/` and `.envs/`**:
   Separate environment overrides (`config/django/{base,local,production,test}.py`) from integration modules (`config/settings/*.py`), backed by a single `config/env.py` and both `.envs/.local/.env.example` and `.envs/.prod/.env.example`. Feature-flag optional backends (S3/MinIO, Sentry) so local and CI runs never crash when external services are disabled.
   See [references/config-and-settings.md](./references/config-and-settings.md).

3. **Build `apps/core/` foundation**:
   Implement domain-agnostic shared primitives and unit tests covering them:
   - `BaseModel` (`UUIDField` PK via `uuid.uuid4`, indexed `created_at` & `updated_at`)
   - `BaseRepository[ModelT]` (`get_queryset`, `get_by_id` with `for_update`, `create`, `save`, `delete`, `exists`)
   - `model_update(...)` helper with `full_clean()` and `update_fields`
   - `ApplicationError` + `custom_exception_handler` + `RequestIDMiddleware`
   - `StandardPagination` + `get_paginated_response` with `drf-spectacular` schema
   - `CacheService`, `IsAdminUser`, `HealthCheckAPI` (`/health/`), and `ReadinessCheckAPI` (`/ready/`)
   See [references/core-foundation.md](./references/core-foundation.md).

4. **Build `apps/users/` (Custom User + JWT)**:
   Configure `AUTH_USER_MODEL = "users.User"` with normalized lowercase `email` as `USERNAME_FIELD`, `UserManager`, `UserRepository`, `AuthService`, and thin `APIView` endpoints using `djangorestframework-simplejwt` (or omit JWT endpoints only if the project explicitly uses another auth mechanism).
   See [references/users-auth-jwt.md](./references/users-auth-jwt.md).

5. **Add Docker & CI (Always Required Unless Opted Out)**:
   Load the `django-docker-devops` skill to create `.dockerignore`, multi-stage `uv` Dockerfiles (`Dockerfile.local`, `Dockerfile.prod`), `docker/entrypoint.sh`, and `docker-compose*.yml` (`db`, `redis`, one-shot `migrate`, `web`, plus Celery workers/beat when Celery is enabled), and add `.github/workflows/ci.yml` plus `README.md` from [references/tooling-docker-ci.md](./references/tooling-docker-ci.md).

## Verification

Before creating domain apps or merging the initial commit, verify every gate passes:

```bash
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv run python manage.py makemigrations --check --dry-run
uv run pytest
```
