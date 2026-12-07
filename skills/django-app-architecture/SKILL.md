---
name: django-app-architecture
description: >-
  Structure and build modular Django domain apps following the strict
  APIView -> Class-Based Service (DI) -> 1:1 Repository -> Model architecture.
  Covers package layout, constructor DI, model_update, Django Admin, signals
  with on_commit, management commands, CacheService, general httpx integrations,
  and automated app scaffolding. Use whenever creating or refactoring a Django app.
---

# Django App Architecture

Every domain app lives under `apps/<domain>/` as a uniform modular package. Even when an app starts with a single model, scaffold the full package layout from day one so growth never triggers a structural refactor.

## Standard App Package Layout

```text
apps/<domain>/
├── __init__.py
├── apps.py                       # AppConfig (connects signals in ready() if used)
├── constants.py                  # StrEnum / TextChoices, Final constants, CACHE_TTL_*
├── exceptions.py                 # Domain errors inheriting ApplicationError
├── signals.py                    # @receiver hooks (dispatch_uid) + custom Signal instances
├── tasks.py                      # Two-phase Celery tasks (thin wrappers calling Services)
├── models/
│   ├── __init__.py               # Re-exports all models and choices
│   └── <entity>.py               # One model per file inheriting BaseModel
├── repositories/
│   ├── __init__.py               # Re-exports all repositories
│   └── <entities>.py             # 1:1 repository inheriting BaseRepository[Entity]
├── services/
│   ├── __init__.py               # Re-exports all domain services
│   └── <entities>.py             # Class-based service with constructor DI
├── api/
│   ├── __init__.py
│   ├── serializers.py            # Explicit Request (Input/Filter) & Response (Output) serializers
│   ├── urls.py                   # app_name + explicit path() routes
│   └── views.py                  # Thin APIView subclasses calling Services only
├── admin/
│   ├── __init__.py               # Imports/registers ModelAdmins
│   └── <entity>.py
├── integrations/                 # Optional: isolated external HTTP clients (httpx + ABC/Protocol)
│   ├── __init__.py
│   ├── base.py                   # Protocol/ABC + frozen result dataclasses
│   └── <provider>.py
├── management/
│   ├── __init__.py
│   └── commands/
│       ├── __init__.py
│       └── <command>.py          # Standardized CLI flags (--dry-run, --sync, --all, --force)
├── migrations/
│   └── __init__.py
└── tests/
    ├── __init__.py
    ├── conftest.py
    ├── factories.py
    ├── test_models.py
    ├── test_repositories.py
    ├── test_services.py
    ├── test_api.py
    ├── test_admin.py
    └── test_tasks.py
```

## Non-Negotiable Layer Boundaries

1. **Views (`api/views.py`)**:
   - Inherit `APIView` (`<Entity><Action>Api`).
   - Inject domain services in `__init__(self, service: MyService | None = None, **kwargs: object)`.
   - Never call Repositories or `Model.objects` directly.
2. **Services (`services/`)**:
   - **Class-based only** with constructor DI (`__init__` defaulting dependencies to concrete instances for production and allowing overrides in tests).
   - Public methods use keyword-only parameters (`*,`).
   - Wrap multi-step writes in `@transaction.atomic` / `with transaction.atomic():` and defer Celery tasks or signals using `transaction.on_commit(...)`.
   - Use `model_update(...)` from `apps/core/services/model_update.py` for partial updates so only changed columns hit the DB (`update_fields`).
3. **Repositories (`repositories/`)**:
   - Strict **1:1 ownership** per persistent model (`BaseRepository[Entity]`).
   - Encapsulate all ORM queries, joins (`select_related`, `prefetch_related`), annotations, `Exists(...)`, `django-filter` querysets, and `select_for_update()`.
   - Return `QuerySet`, `Model | None`, counts, or typed DTOs—never raise HTTP exceptions.
4. **Models (`models/`)**:
   - Inherit `BaseModel` (`UUIDField` PK + timestamps).
   - Keep logic limited to `clean()`, `Meta.constraints`, `Meta.indexes`, simple `@property` helpers on local fields, and atomic attribute-setting methods.
5. **Admin (`admin/`)**:
   - Modular `ModelAdmin` files under `admin/`, registered in `admin/__init__.py`.
   - Optimize list queries via `get_queryset()` (`select_related`, `prefetch_related`, `autocomplete_fields`).
   - Delegate state-changing `@admin.action` methods to domain Services—never mutate workflow states directly in admin.
   - Mark audit/financial/log models read-only (`has_add_permission = False`, `has_delete_permission = False`, `readonly_fields`).
6. **Signals (`signals.py`) & Management Commands (`management/commands/`)**:
   - Register receivers inside `AppConfig.ready()` with explicit `dispatch_uid`. Use signals only for cross-app decoupling or cache invalidation—never core domain workflows.
   - Standardize operational CLI flags across management commands: `--dry-run`, `--all`, `--force`, `--sync`.

## Scaffolding a New App

Run the bundled scaffolding script to generate a compliant app skeleton:

```bash
python skills/django-app-architecture/scripts/scaffold_app.py <app_name> --entity <EntityName>
```

Options:
- `--base-dir apps` (default)
- `--with-integrations` (includes `integrations/` package skeleton)
- `--dry-run` (preview created paths without modifying files)
- `--force` (overwrite existing files)

Then add `"apps.<app_name>"` to `INSTALLED_APPS`, wire `api/urls.py` into `config/urls.py`, and run `uv run python manage.py makemigrations <app_name>`.

## Detailed References

- Ready-to-use layer templates (Service, Repository, `model_update`, Admin, Signals, Management Command): [references/layer-templates.md](./references/layer-templates.md)
- General Redis caching (`CacheService`) and external HTTP client (`integrations/`): [references/integrations-and-cache.md](./references/integrations-and-cache.md)

## Verification

After adding or refactoring an app, verify layer compliance and static checks:

```bash
uv run ruff check apps/<app_name>
uv run ruff format --check apps/<app_name>
uv run pyright apps/<app_name>
uv run pytest apps/<app_name>
```
