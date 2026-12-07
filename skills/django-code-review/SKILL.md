---
name: django-code-review
description: >-
  Audit Django + DRF pull requests and codebases for strict layer compliance
  (APIView -> Service -> Repository -> Model), N+1 queries, unsafe migrations,
  missing OpenAPI schemas, Celery anti-patterns, security flaws, and test gaps.
  Includes an automated AST checker script. Use when reviewing Django PRs or
  auditing an existing project against the architecture standard.
---

# Django Architecture & PR Code Review

Run the automated architecture checker first, then inspect business semantics, query plans, migrations, and test coverage using the rubric below.

## Step 1: Run Automated Architecture & Tooling Checks

```bash
python skills/django-code-review/scripts/check_architecture.py apps
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv run python manage.py makemigrations --check --dry-run
uv run pytest
```

`check_architecture.py` flags:
- `ModelViewSet`, `GenericViewSet`, or DRF generic CRUD mixins
- Direct ORM (`*.objects.*`) or Repository imports inside `api/views.py`
- Standalone `selectors.py` or function-based services in `services/`
- Non-abstract domain models not inheriting `BaseModel`
- Deprecated `CheckConstraint(check=...)` or `NullBooleanField`
- `APIView` handlers missing `@extend_schema`
- Direct `@shared_task` function decoration instead of two-phase `Task = shared_task(...)(_fn)`
- `.delay()` / `.apply_async()` calls outside `transaction.on_commit(...)`
- Legacy `unittest.TestCase` or `APITestCase` in `tests/`

## Step 2: Semantic Audit Checklist

### A. Layering & Dependencies
- Do Views only validate serializers, delegate to injected Services, and serialize responses?
- Do Services inject Repositories and collaborators via `__init__` and accept `*,` keyword-only arguments?
- Does every persistent model have a 1:1 `BaseRepository[ModelT]`?

### B. Models, Migrations & Queries
- Are invariants enforced with `Meta.constraints` (`CheckConstraint(condition=...)`, `UniqueConstraint`) and `clean()`?
- Do partial updates use `model_update(..., update_fields=...)`?
- Are new migrations safe under zero-downtime deployment (no blocking non-concurrent indexes on big tables, no bare `NOT NULL` additions without default/backfill, data migrations using `apps.get_model()` with `reverse_code`)?
- Are list endpoints/repositories protected against N+1 (`select_related`, `prefetch_related`, `Exists`) and verified with `django_assert_num_queries`?
- Do concurrent state transitions wrap `select_for_update()` inside `transaction.atomic()`?

### C. API, Errors & Localization
- Are Input, Filter, and Output serializers separated and `read_only_fields` set?
- Are callback/media URLs built with `request.build_absolute_uri(...)` (no hardcoded `BACKEND_BASE_URL`)?
- Do Services raise `ApplicationError` subclasses rather than `Http404` or `ValueError`?
- Are code, comments, docstrings, and logs strictly in English, and API messages clean/localizable?

### D. Celery, Security & Testing
- Do tasks accept primitive IDs only, handle `SoftTimeLimitExceeded`, and avoid circular imports?
- Are object-level ownership checks enforced on user-scoped endpoints (preventing IDOR)?
- Are external HTTP clients wrapped in `integrations/` with explicit timeouts and mocked in tests?

## Step 3: Report Format

Group findings by severity with exact `file:line` references and concrete fixes:
- **CRITICAL**: Security vulnerabilities (IDOR, secrets logged, missing auth), data corruption, or non-atomic race conditions.
- **HIGH**: Architecture boundary violations (`View -> Repo/ORM`, `ModelViewSet`, function-based service), unsafe blocking migrations, or missing `on_commit`.
- **MEDIUM**: N+1 queries, missing `@extend_schema`, missing `full_clean()`, or missing test coverage for edge cases.
- **LOW**: Naming, docstring, or minor refactor suggestions.
