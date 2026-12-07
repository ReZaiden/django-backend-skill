---
name: django-models-migrations
description: >-
  Design Django 5.1+ models, database constraints, clean()/full_clean()
  validation, zero-downtime PostgreSQL migrations, N+1-free Repository queries,
  and row-level concurrency locking. Use when adding/modifying Django models,
  writing migrations, optimizing slow ORM queries, or guarding concurrent writes.
---

# Django Models, Migrations & Query Performance

Models define schema and database-level invariants—never orchestration, external I/O, or cross-model business workflows.

## Model Design Rules

1. **Inherit `BaseModel`**: Every persistent model inherits `apps.core.models.BaseModel` (`UUIDField` PK via `uuid.uuid4`, indexed `created_at`, `updated_at`).
2. **1:1 File Split**: Place one model (plus its tightly coupled `TextChoices` or `constants.py` enums) per file in `apps/<domain>/models/<entity>.py`, and re-export all models from `models/__init__.py`.
3. **Explicit Foreign Key Semantics**:
   - Use `on_delete=models.PROTECT` for financial, ledger, audit, or configuration links so parent deletion never silently destroys history.
   - Use `CASCADE` or `SET_NULL` deliberately; never store loose `CharField` identifiers instead of foreign keys.
4. **Validation (`clean` + `full_clean` + `Meta.constraints`)**:
   - Enforce database-level invariants with `Meta.constraints` (`CheckConstraint(condition=...)`, `UniqueConstraint`). Never use the deprecated `CheckConstraint(check=...)` argument.
   - Use `clean()` for simple multi-field, non-relational checks on the instance.
   - Always trigger `instance.full_clean()` before `save()` (handled automatically by `BaseRepository.create()`, `BaseRepository.save()`, and `model_update()`). Since Django 4.1+, `full_clean()` validates `Meta.constraints` too.
5. **Thin Properties & Methods Only**:
   - Allowed: simple `@property` derived values on local fields (e.g., `is_expired`), focused methods with arguments (`is_within(dt)`), or coupled attribute setters (`set_token(...)`).
   - Forbidden: querying related tables inside serialized `@property` methods (causes N+1), sending emails, dispatching Celery tasks, or calling external APIs.
6. **Immutable Public Slugs**: Never mutate a published entity's `slug` during routine metadata edits.

## Zero-Downtime Migration Rules

- **Never edit an already-applied migration** after merge/deployment.
- **Check in CI**: Every PR must pass `python manage.py makemigrations --check --dry-run`.
- **Adding required fields to populated tables**: Add nullable or Django 5+ `db_default=...`, deploy, backfill in batches, then enforce non-null in a follow-up migration.
- **Large table indexes**: Use `django.contrib.postgres.operations.AddIndexConcurrently` inside a dedicated migration with `atomic = False`.
- **Data migrations**: Always use `apps.get_model("app_label", "ModelName")`, provide a reversible `reverse_code`, and process rows in chunks (`iterator(chunk_size=1000)`).

## Query Optimization & Concurrency Locking

All query tuning lives inside `apps/<domain>/repositories/<entities>.py`:
- Eliminate N+1 queries with `select_related` (FK/OneToOne) and `prefetch_related` / `Prefetch(..., to_attr=...)` (M2M/reverse FK).
- Use `Exists(subquery)` instead of `COUNT(*)` joins for boolean flags (`is_favorited`).
- Use `F()` expressions for atomic counters and `bulk_create` / `bulk_update` for batch writes.
- Use `select_for_update(of=("self",))` (or `skip_locked=True` for job queues) inside `transaction.atomic()`, ordering multi-row locks deterministically by primary key to avoid deadlocks.

## Detailed References

- Constraints (`CheckConstraint(condition=...)`, `UniqueConstraint`) & `clean()`/`full_clean()`: [references/constraints-and-validation.md](./references/constraints-and-validation.md)
- Zero-downtime schema changes & safe data migrations: [references/zero-downtime-migrations.md](./references/zero-downtime-migrations.md)
- N+1 prevention, `Prefetch`, `Exists`, `bulk_*`, and `select_for_update`: [references/query-optimization-locking.md](./references/query-optimization-locking.md)

## Verification

```bash
uv run python manage.py makemigrations --check --dry-run
uv run ruff check apps/<domain>/models apps/<domain>/repositories
uv run pyright apps/<domain>/models apps/<domain>/repositories
uv run pytest apps/<domain>/tests/test_models.py apps/<domain>/tests/test_repositories.py
```
