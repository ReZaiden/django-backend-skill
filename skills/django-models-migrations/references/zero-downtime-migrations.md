# Zero-Downtime Migrations & Database Evolution

Production deployments often run old and new application code concurrently while migrations execute. Structure schema changes so both old and new revisions work cleanly during rollout.

## 1. Golden Rules

1. **Never modify or delete applied migrations** already merged to `main` or deployed to shared environments.
2. **Generate clean migrations locally** and verify no drift exists in CI:
   ```bash
   uv run python manage.py makemigrations --check --dry-run
   ```
3. **Separate schema and data migrations** into distinct migration files so DDL locks never hold open slow row backfills.
4. **Keep transactions short**: Heavy table rewrites block concurrent reads/writes under `ACCESS EXCLUSIVE` locks.

## 2. Safe Column Additions

- **Never add a non-nullable column without a safe default** to a populated table—Postgres rewrites or validates rows under table lock, and old app containers inserting rows will crash.
- **Two-step rollout (or Django 5+ `db_default`)**:
  1. Add field with `null=True` (or `db_default=...` in Django 5.0+ where database-level default suffices).
  2. Deploy application code writing the new field.
  3. Backfill existing rows via a batched data migration.
  4. Apply `NOT NULL` (or `AddConstraint` with `NOT VALID` + `VALIDATE CONSTRAINT` via `SeparateDatabaseAndState` / raw SQL for huge tables).

## 3. Safe Column & Table Removal

1. Remove all Python references to the field from Models, Repositories, Services, Serializers, and Admin; deploy first.
2. Use `migrations.SeparateDatabaseAndState` to remove the field from Django's migration state (`state_operations=[migrations.RemoveField(...)]`) while keeping `database_operations=[]` until old workers drain.
3. Drop the physical column in a subsequent migration (`RunSQL("ALTER TABLE ... DROP COLUMN IF EXISTS ...")` or standard `RemoveField`).

## 4. Non-Blocking PostgreSQL Indexes (`AddIndexConcurrently`)

On large tables, standard `CREATE INDEX` blocks all writes (`INSERT`, `UPDATE`, `DELETE`) until indexing finishes. Create indexes concurrently in an isolated migration:

```python
from django.contrib.postgres.operations import AddIndexConcurrently
from django.db import migrations, models


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ("orders", "0003_order_external_ref"),
    ]

    operations = [
        AddIndexConcurrently(
            model_name="order",
            index=models.Index(
                fields=["status", "created_at"],
                name="idx_order_status_created",
            ),
        ),
    ]
```

## 5. Safe Data Migrations

- Retrieve historical models with `apps.get_model("app_label", "ModelName")`—never import current models directly from `apps/<app>/models/`.
- Always implement `reverse_code` (`migrations.RunPython.noop` only when intentionally one-way).
- Batch updates with primary-key pagination or `.iterator(chunk_size=1000)` + `bulk_update(..., batch_size=500)`.

```python
from django.db import migrations


def backfill_normalized_emails(apps, schema_editor) -> None:
    User = apps.get_model("users", "User")
    batch: list[object] = []
    for user in User.objects.only("id", "email").iterator(chunk_size=1000):
        lowered = user.email.strip().lower()
        if user.email != lowered:
            user.email = lowered
            batch.append(user)
        if len(batch) >= 500:
            User.objects.bulk_update(batch, ["email"])
            batch.clear()
    if batch:
        User.objects.bulk_update(batch, ["email"])


class Migration(migrations.Migration):
    dependencies = [("users", "0001_initial")]
    operations = [
        migrations.RunPython(backfill_normalized_emails, reverse_code=migrations.RunPython.noop),
    ]
```
