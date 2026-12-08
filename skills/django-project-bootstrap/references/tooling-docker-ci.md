# Tooling, Docker & CI Configuration

## `pyproject.toml` (`uv`, Ruff, Pyright, Pytest)

```toml
[project]
name = "project-backend"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
    "celery[redis]>=5.4,<6.0",
    "django>=5.1,<6.0",
    "django-celery-beat>=2.7,<3.0",
    "django-cors-headers>=4.6,<5.0",
    "django-environ>=0.12,<1.0",
    "django-filter>=24.3,<26.0",
    "django-storages[s3]>=1.14,<2.0",
    "djangorestframework>=3.15,<4.0",
    "djangorestframework-simplejwt>=5.4,<6.0",
    "drf-spectacular>=0.28,<1.0",
    "gunicorn>=23.0,<24.0",
    "httpx>=0.28,<1.0",
    "psycopg[binary]>=3.2,<4.0",
    "redis>=5.2,<6.0",
    # Optional: include when Sentry observability is enabled
    # "sentry-sdk[django,celery]>=2.20,<3.0",
]

[dependency-groups]
dev = [
    "django-stubs[compatible-mypy]>=5.1,<6.0",
    "djangorestframework-stubs>=3.15,<4.0",
    "factory-boy>=3.3,<4.0",
    "faker>=33.0,<38.0",
    "pre-commit>=4.0,<5.0",
    "pyright>=1.1.390",
    "pytest>=8.3,<9.0",
    "pytest-cov>=6.0,<7.0",
    "pytest-django>=4.9,<5.0",
    "ruff>=0.9,<1.0",
]

[tool.ruff]
line-length = 100
target-version = "py312"
extend-exclude = ["**/migrations/*", ".agents"]

[tool.ruff.lint]
select = [
    "E", "F", "I",   # pycodestyle, pyflakes, isort
    "B", "C4",       # flake8-bugbear, flake8-comprehensions
    "DJ",            # flake8-django
    "UP",            # pyupgrade
    "RUF",           # Ruff-specific rules
    "D",             # pydocstyle
    "ANN",           # flake8-annotations
]
ignore = [
    "D203", "D213",
    "D100", "D101", "D102", "D103", "D104", "D105", "D106", "D107",
    "RUF012",        # Django Meta/Admin mutable class attributes
]

[tool.ruff.lint.per-file-ignores]
"**/tests/*" = ["ANN001", "ANN002", "ANN003", "ANN201", "ANN202"]
"**/conftest.py" = ["ANN001", "ANN002", "ANN003", "ANN201", "ANN202"]

[tool.pyright]
pythonVersion = "3.12"
typeCheckingMode = "standard"
venvPath = "."
venv = ".venv"
include = ["apps", "config", "manage.py", "conftest.py"]
exclude = ["**/migrations", "**/__pycache__", ".venv", ".git", ".agents"]
reportMissingImports = true
reportUnusedImport = true
reportUnusedVariable = true
reportPrivateImportUsage = true
# django-stubs defines Model.objects expecting mypy's plugin to narrow manager types
reportIncompatibleVariableOverride = false

[tool.pytest.ini_options]
DJANGO_SETTINGS_MODULE = "config.django.test"
python_files = ["test_*.py", "*_test.py"]
addopts = "--strict-markers -ra --cov=apps --cov-report=term-missing"
```

## `.gitattributes` & `.pre-commit-config.yaml`

Keep shell scripts LF-terminated on Windows so container entrypoints never fail with CRLF errors:

```text
* text=auto
*.sh text eol=lf
```

```yaml
repos:
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.9.9
    hooks:
      - id: ruff
        args: [--fix]
      - id: ruff-format
```

## `.envs/.local/.env.example` Key Defaults

Include local CSRF defaults (`DJANGO_CSRF_TRUSTED_ORIGINS=http://localhost:8000,http://127.0.0.1:8000`), `DATABASE_URL=postgres://postgres:postgres@db:5432/app_db`, `REDIS_URL=redis://redis:6379/0`, and `USE_S3_STORAGE=False` (plus `S3_ENDPOINT_URL=http://minio:9000` / `S3_PUBLIC_ENDPOINT_URL=http://127.0.0.1:9000` when MinIO is enabled).

## Docker Multi-Environment Setup

Load the `django-docker-devops` skill (`skills/django-docker-devops/SKILL.md` and `references/docker-compose-templates.md`) for full copy-ready templates and container rules:

- `.dockerignore` (preventing `.env` / `.venv` leakage)
- `docker/entrypoint.sh` (`exec "$@"` for clean PID 1 `SIGTERM` shutdown)
- `docker/Dockerfile.local` & multi-stage `docker/Dockerfile.prod` (`uv sync --frozen --no-dev`, non-root `app` user)
- `docker-compose.yml`, `docker-compose.override.yml`, and `docker-compose.prod.yml` (dedicated one-shot `migrate` gate, queue-isolated Celery workers, single `celery_beat` replica, healthchecks, log rotation, and internal-only DB/Redis networking)

## `.github/workflows/ci.yml`

```yaml
name: CI

on:
  pull_request:
  push:
    branches: [main]

jobs:
  quality:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16-alpine
        env:
          POSTGRES_DB: app_test
          POSTGRES_USER: postgres
          POSTGRES_PASSWORD: postgres
        ports: ["5432:5432"]
        options: >-
          --health-cmd pg_isready
          --health-interval 10s
          --health-timeout 5s
          --health-retries 5
      redis:
        image: redis:7-alpine
        ports: ["6379:6379"]

    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v5
      - run: uv sync --frozen
      - run: uv run ruff check .
      - run: uv run ruff format --check .
      - run: uv run pyright
      - run: uv run python manage.py makemigrations --check --dry-run
        env:
          DJANGO_SETTINGS_MODULE: config.django.test
          DJANGO_SECRET_KEY: ci-dummy-secret-key
      - run: uv run pytest
        env:
          DATABASE_URL: postgres://postgres:postgres@localhost:5432/app_test
          REDIS_URL: redis://localhost:6379/0
          DJANGO_SECRET_KEY: ci-dummy-secret-key
```
