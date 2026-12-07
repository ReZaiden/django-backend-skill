# Celery Patterns, Worker Safety & Celery Beat Reference

## 1. Two-Phase Task with `on_failure`, Timeout & Retry Safety

```python
# apps/orders/tasks.py
import logging
from typing import Any

from celery import Task, shared_task
from celery.exceptions import SoftTimeLimitExceeded

from apps.orders.exceptions import OrderError

logger = logging.getLogger(__name__)


def _process_order_task_failure(
    self: Task,
    exc: Exception,
    task_id: str,
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    einfo: object,
) -> None:
    """Persist terminal failure state after all retries are exhausted."""
    order_id = str(kwargs.get("order_id") or (args[0] if args else ""))
    if not order_id:
        return

    from apps.orders.services import OrderService

    logger.error("Order task %s permanently failed for order %s: %s", task_id, order_id, exc)
    OrderService().mark_failed(order_id=order_id, reason=str(exc))


def _process_order_task(self: Task, order_id: str) -> str:
    """Thin async entrypoint delegating business logic to OrderService."""
    from apps.orders.services import OrderService

    service = OrderService()
    try:
        service.process_order(order_id=order_id)
        return f"Processed order {order_id}"
    except SoftTimeLimitExceeded:
        logger.error("Soft time limit exceeded for order %s", order_id)
        service.mark_failed(order_id=order_id, reason="Task exceeded soft time limit")
        return f"Timed out: {order_id}"
    except OrderError as exc:
        # Domain errors are deterministic; do not retry blindly.
        logger.warning("Permanent domain failure for order %s: %s", order_id, exc)
        raise
    except Exception as exc:
        logger.exception("Transient error processing order %s: %s", order_id, exc)
        raise self.retry(exc=exc) from exc


process_order_task: Task = shared_task(
    bind=True,
    name="apps.orders.tasks.process_order_task",
    queue="default",
    acks_late=True,
    max_retries=3,
    default_retry_delay=60,
    retry_backoff=True,
    retry_jitter=True,
    soft_time_limit=120,
    time_limit=150,
    on_failure=_process_order_task_failure,
)(_process_order_task)
```

### Dispatching from a Service (`apps/orders/services/orders.py`)

```python
from django.db import transaction

from apps.orders.tasks import process_order_task as process_order_celery_task


class OrderService:
    ...

    @transaction.atomic
    def submit_order(self, *, order_id: str) -> Order:
        order = self.order_repo.get_by_id(object_id=order_id, for_update=True)
        ...
        transaction.on_commit(lambda: process_order_celery_task.delay(order_id=str(order.id)))
        return order
```

---

## 2. Production `config/settings/celery.py`

```python
from kombu import Queue

from config.env import env

CELERY_BROKER_URL = env.str("CELERY_BROKER_URL", default="redis://localhost:6379/1")
CELERY_RESULT_BACKEND = env.str("CELERY_RESULT_BACKEND", default=CELERY_BROKER_URL)

CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = "UTC"

# Reliability & memory leak protection
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_WORKER_MAX_TASKS_PER_CHILD = 50
CELERY_TASK_SOFT_TIME_LIMIT = 120
CELERY_TASK_TIME_LIMIT = 150

# Queue isolation
CELERY_TASK_DEFAULT_QUEUE = "default"
CELERY_TASK_QUEUES = (
    Queue("default"),
    Queue("high_priority"),
    Queue("heavy"),
)

CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"
```

Split large task modules into a package (`tasks/domain_a.py`, `tasks/domain_b.py`) and re-export all `Task` objects in `tasks/__init__.py` so `app.autodiscover_tasks()` registers every task.

---

## 3. Centralized Periodic Tasks (`setup_periodic_tasks`)

Following HackSoftware's periodic task discipline, register scheduled jobs in one deploy-time management command (`apps/core/management/commands/setup_periodic_tasks.py`):

```python
from typing import Any

from django.core.management.base import BaseCommand
from django.db import transaction
from django_celery_beat.models import CrontabSchedule, PeriodicTask, PeriodicTasks

from apps.orders.tasks import reconcile_pending_orders_task


class Command(BaseCommand):
    help = "Idempotently sync django-celery-beat periodic tasks."

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:  # noqa: ANN401
        definitions = [
            {
                "name": "Reconcile stale pending orders every 15 minutes",
                "task": reconcile_pending_orders_task.name,
                # https://crontab.guru/#*/15_*_*_*_*
                "cron": {
                    "minute": "*/15",
                    "hour": "*",
                    "day_of_week": "*",
                    "day_of_month": "*",
                    "month_of_year": "*",
                    "timezone": "UTC",
                },
                "enabled": True,
            },
        ]

        active_names: set[str] = set()
        for item in definitions:
            cron, _ = CrontabSchedule.objects.get_or_create(**item["cron"])
            task_obj, _ = PeriodicTask.objects.update_or_create(
                name=item["name"],
                defaults={
                    "task": item["task"],
                    "crontab": cron,
                    "enabled": item["enabled"],
                },
            )
            active_names.add(task_obj.name)

        PeriodicTask.objects.exclude(name__in=active_names).filter(
            task__startswith="apps.",
        ).delete()
        PeriodicTasks.update_changed()
        self.stdout.write(self.style.SUCCESS(f"Synced {len(active_names)} periodic tasks."))
```

Run `uv run python manage.py setup_periodic_tasks` during deployment pipelines so schedules stay version-controlled in code rather than drifting via manual Admin edits.
