---
name: django-celery-async
description: >-
  Write Pyright-compliant two-phase Celery tasks, transaction.on_commit
  dispatches, on_failure callbacks, SoftTimeLimitExceeded handling, isolated
  queues, worker safety settings, and django-celery-beat periodic task setup.
  Use when creating background jobs, retries, or scheduled tasks in Django.
---

# Celery Async Tasks & Periodic Jobs

Treat Celery tasks strictly as thin async entrypoints into the Service layer—never place business logic directly inside `tasks.py`.

## Core Rules

1. **Two-Phase Pyright-Compliant Task Binding**:
   Never decorate a typed function directly with `@shared_task(...)`, because Celery's untyped decorator breaks `pyright` `.delay()` and `self` inference. Define `_task_name(self: Task, ...)` first, then bind `task_name: Task = shared_task(...)(_task_name)`.
2. **Prevent Circular Imports**:
   - Inside `tasks.py`, import domain `Service` classes inside the task function body (or helper).
   - Inside `services/`, import tasks at module level aliased with a `_task` suffix:
     `from apps.emails.tasks import send_email as send_email_task`
3. **Commit-Safe Dispatch (`transaction.on_commit`)**:
   Always trigger `.delay(...)` / `.apply_async(...)` inside `transaction.on_commit(lambda: ...)` so workers never execute before the database transaction commits.
4. **Primitive Arguments & Idempotent Execution**:
   Pass primitive IDs (`str(entity.id)`)—never ORM model instances or complex objects. Inside the Service, re-fetch under `select_for_update()` (via Repository `for_update=True`) and verify preconditions idempotently.
5. **Resilient Retries, Timeouts & `on_failure`**:
   - Set `acks_late=True`, `retry_backoff=True`, `retry_jitter=True`, and bounded `max_retries`.
   - Catch `SoftTimeLimitExceeded` explicitly, log it, mark the entity failed if applicable, and return cleanly without useless retries.
   - Re-raise permanent domain failures without retrying; retry unexpected transient failures with `raise self.retry(exc=exc) from exc`.
   - Attach an `on_failure=_<task_name>_failure` callback calling a Service when final exhaustion needs terminal state persistence.
6. **Queue Isolation & Worker Hardening**:
   Route slow/heavy workloads (`heavy`, `reports`, `integrations`) to separate queues from fast user-facing jobs (`default`, `high_priority`). Configure `CELERY_WORKER_PREFETCH_MULTIPLIER = 1`, `CELERY_TASK_ACKS_LATE = True`, `CELERY_TASK_REJECT_ON_WORKER_LOST = True`, and `CELERY_WORKER_MAX_TASKS_PER_CHILD = 50`.
7. **Periodic Tasks (`django-celery-beat`)**:
   Use `DatabaseScheduler` paired with an idempotent `setup_periodic_tasks` management command (with `crontab.guru` comments for every schedule) run during deployment.

## Detailed Reference

- Full two-phase task implementation, `on_failure` callback, `config/settings/celery.py`, and `setup_periodic_tasks` command: [references/celery-patterns-and-beat.md](./references/celery-patterns-and-beat.md)

## Verification

```bash
uv run ruff check apps/<domain>/tasks.py config/settings/celery.py
uv run pyright apps/<domain>/tasks.py
uv run pytest apps/<domain>/tests/test_tasks.py
```
