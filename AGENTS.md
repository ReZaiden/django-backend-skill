# Django Backend Engineering Rules

> Scope: Apply these rules whenever designing, writing, refactoring, or reviewing a Python/Django + Django REST Framework backend project.

## 1. Strict Unidirectional Architecture (No Exceptions)

Every feature MUST follow this strict dependency chain:

`APIView -> Class-Based Service (DI) -> 1:1 Repository -> Model`

- **Views (`api/views.py`)**: Inherit `rest_framework.views.APIView` (`<Entity><Action>Api`). Never use `ModelViewSet`, `GenericViewSet`, or DRF CRUD mixins. Views only validate input serializers, invoke an injected `Service`, and serialize output. **Views MUST NEVER access Repositories or Django ORM (`Model.objects`) directly.**
- **Services (`services/`)**: Class-based only with constructor Dependency Injection (`__init__`). Function-based services and standalone `selectors.py` modules are forbidden. All public service methods MUST use keyword-only arguments (`*,`).
- **Repositories (`repositories/`)**: Strict 1:1 mapping per persistent model, inheriting `BaseRepository[ModelT]`. All ORM queries, `select_related`, `prefetch_related`, annotations, `Exists` subqueries, and `django-filter` querysets live here.
- **Models (`models/`)**: Keep models thin (schema, `Meta.constraints`, `Meta.indexes`, simple `@property` derived values on local fields, `clean()`). Never call external APIs, enqueue Celery tasks, or orchestrate cross-model workflows inside models, `save()`, `signals.py`, or `admin/`.

## 2. Standard Directory & App Anatomy

- **Project layout**: Include the complete baseline on every new project unless the user explicitly opts out: `config/env.py`, `config/django/{base,local,production,test}.py`, `config/settings/*.py`, `apps/core/`, `apps/users/`, `apps/<domain>/`, `.envs/.{local,prod}/.env.example`, `docker/{Dockerfile.local,Dockerfile.prod,entrypoint.sh}`, `.gitattributes`, `.dockerignore`, `docker-compose*.yml`, `.pre-commit-config.yaml`, `.github/workflows/ci.yml`, `pyproject.toml`, and `README.md`.
- **Modular app packages**: Even for single-model apps, split into packages (`models/`, `repositories/`, `services/`, `api/`, `admin/`, `tests/`) plus `constants.py`, `exceptions.py`, `tasks.py`, `signals.py`, `apps.py`.
- **Package exports**: Re-export public classes from `models/__init__.py`, `repositories/__init__.py`, `services/__init__.py`, and register admins in `admin/__init__.py`.

## 3. Data Integrity, Error Contract & Localization

- **Primary Keys & Timestamps**: All persistent models inherit `apps.core.models.BaseModel` (`UUIDField` PK via `uuid.uuid4`, indexed `created_at` and `updated_at`).
- **Validation**: Enforce database invariants with `Meta.constraints` (`CheckConstraint(condition=...)`, `UniqueConstraint`) and `clean()`. Call `full_clean()` before `save()` in services and use `model_update(..., update_fields=...)` for partial updates.
- **Exception Contract**: Services raise domain exceptions inheriting from `ApplicationError` (never `Http404` or raw `ValueError` for client errors). `custom_exception_handler` normalizes all `ApplicationError`, DRF exceptions, and `DjangoValidationError` into `{"message": "...", "extra": {...}}`.
- **Language Boundary**: Keep all code, identifiers, comments, docstrings, and logs strictly in **English**. Keep API-facing messages configurable/localizable at the boundary (`ApplicationError.message`, `DRF_DEFAULT_MESSAGES_MAP`, serializer `error_messages`).

## 4. Transactions, Celery & External I/O

- Wrap multi-step state mutations in `transaction.atomic()` and defer every `.delay()` / `.apply_async()` or signal trigger with `transaction.on_commit(...)`.
- Celery tasks MUST use the two-phase Pyright-compliant pattern (`task_name: Task = shared_task(...)(_fn)`), import services inside the task body (or lazy DI) to prevent circular imports, set `acks_late=True`, handle `SoftTimeLimitExceeded`, and define `_<task>_failure` `on_failure` callbacks where terminal state updates are needed.
- Alias imported tasks with `_task` suffix (`from apps.emails.tasks import send_email as send_email_task`).
- Isolate external HTTP calls behind `integrations/` adapters using `httpx` with explicit timeouts. Never call external networks inside tests.

## 5. Testing & Mandatory Quality Gates

- Use pure `pytest` + `pytest-django` test functions (`@pytest.mark.django_db`), `conftest.py` fixtures, `factory_boy` + `faker`, and `monkeypatch`. **Never use `unittest.TestCase` or `APITestCase`.**
- Mirror app layers in `apps/<domain>/tests/` (`test_models.py`, `test_repositories.py`, `test_services.py`, `test_api.py`, `test_admin.py`, `test_tasks.py`).
- Every endpoint MUST carry `@extend_schema` (`drf-spectacular`) with explicit `tags`, `summary`, `request`, and `responses`.
- Use `uv` for dependency management (`pyproject.toml` + `uv.lock`). Every change MUST pass without suppressed errors:
  - `uv run ruff check .`
  - `uv run ruff format --check .`
  - `uv run pyright`
  - `uv run pytest`

## 6. Git Workflow & Commit Suggestions

- After completing meaningful code or configuration changes in a Git repository, inspect uncommitted changes (`git status --short` and `git diff --stat` if needed) and end your response with **one concise single-line Conventional Commit message** (`<type>(<scope>): <summary>`, imperative mood, <=72 chars; types: `feat`, `fix`, `refactor`, `test`, `chore`, `docs`).
- **Never run `git commit` or `git push` automatically** unless the user explicitly asks you to commit or push.

## 7. Skill Routing Guide

Load the relevant skill on demand for detailed patterns, skeletons, and checklists:

| Task / Area | Skill to Load |
| :--- | :--- |
| New project setup, `config/`, `apps/core`, `apps/users` (JWT), `uv`, CI (also load `django-docker-devops`) | `django-project-bootstrap` |
| Dockerfiles (`uv` multi-stage), `.dockerignore`, `docker-compose*.yml`, worker containers | `django-docker-devops` |
| New app creation, `scaffold_app.py`, Services/DI, Repositories, Admin, Signals, Commands, `CacheService`, `integrations/` | `django-app-architecture` |
| Model design, `clean()`/`full_clean()`, Constraints, zero-downtime migrations, N+1 prevention, `select_for_update` | `django-models-migrations` |
| Thin `APIView`, Input/Output/Filter serializers, `django-filter`, Pagination, OpenAPI, S3 uploads, `Idempotency-Key` | `django-api-drf` |
| `ApplicationError` hierarchy, `custom_exception_handler`, JSON logging, Request ID, Sentry, localization | `django-error-handling` |
| Two-phase Celery tasks, retries/timeouts, queues, `on_failure`, `django-celery-beat` (`setup_periodic_tasks`) | `django-celery-async` |
| `pytest-django`, `factory_boy` + `faker`, `monkeypatch`, `django_assert_num_queries`, `on_commit` testing | `django-testing-pytest` |
| Production hardening, object-level ownership, throttling, upload validation, SSRF/HMAC, `/health/` vs `/ready/` | `django-security-ops` |
| PR audit, architecture compliance check (`check_architecture.py`), anti-pattern detection | `django-code-review` |
