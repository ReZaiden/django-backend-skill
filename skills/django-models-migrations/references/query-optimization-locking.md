# ORM Query Optimization & Concurrency Locking

All query composition and locking helpers belong inside `apps/<domain>/repositories/`.

## 1. Eliminating N+1 Queries

- **`select_related`**: Use for `ForeignKey` and `OneToOneField` joins executed in a single SQL `JOIN`.
- **`prefetch_related` + `Prefetch`**: Use for `ManyToManyField` and reverse `ForeignKey` relations, filtering/ordering child querysets cleanly:

```python
from django.db.models import Exists, OuterRef, Prefetch, QuerySet

from apps.orders.models import Order, OrderItem, OrderRefund


class OrderRepository(BaseRepository[Order]):
    model = Order

    def list_for_user(self, *, user_id: str) -> QuerySet[Order]:
        active_items = Prefetch(
            "items",
            queryset=OrderItem.objects.select_related("product").order_by("created_at"),
            to_attr="prefetched_items",
        )
        has_refund = Exists(
            OrderRefund.objects.filter(order_id=OuterRef("pk")),
        )
        return (
            self.get_queryset()
            .filter(user_id=user_id)
            .select_related("user")
            .prefetch_related(active_items)
            .annotate(has_refund=has_refund)
            .order_by("-created_at")
        )
```

## 2. QuerySet Efficiency Rules

- **Check existence**: Always call `qs.exists()`, never `len(qs) > 0` or `bool(qs)`.
- **Count rows**: Always call `qs.count()`, never `len(qs)`.
- **Avoid unnecessary columns**: Use `.only(...)` or `.values(...)` / `.values_list(...)` when loading large text/JSON columns in background jobs or exports.
- **Atomic counters**: Use `F("view_count") + 1` via `QuerySet.update(...)` instead of Python read-modify-write.
- **Bulk writes**: Use `bulk_create(objs, batch_size=500)` and `bulk_update(objs, fields=[...], batch_size=500)` for multi-row updates.
- **Streaming huge datasets**: Use `.iterator(chunk_size=1000)` inside batch commands/workers so Django does not cache every model instance in RAM.

## 3. Row-Level Locking & Deadlock Prevention

Whenever two concurrent requests or workers might mutate the same row (balances, inventory, status transitions, webhook fulfillment):

1. Wrap the operation in `with transaction.atomic():`.
2. Acquire the row lock via Repository (`for_update=True`), using `of=("self",)` when `select_related` joins other tables so PostgreSQL locks only the target table.
3. Re-check idempotency/state preconditions **after** acquiring the lock.
4. When locking multiple rows in one transaction, sort their IDs first (`order_by("id")`) so concurrent transactions acquire locks in identical order and never deadlock.
5. Use `skip_locked=True` inside worker polling queries so multiple Celery workers never contend on the same pending rows.

```python
def lock_pending_batch(self, *, limit: int = 50) -> list[Order]:
    """Claim pending rows concurrently without blocking other workers."""
    return list(
        self.model.objects.select_for_update(skip_locked=True)
        .filter(status="pending")
        .order_by("created_at")[:limit]
    )
```
