# `apps/core` Foundation

Keep `apps/core` completely domain-agnostic. Every other app may import from `apps.core`, while `apps.core` must never import from domain apps.

## Package Layout

```text
apps/core/
├── __init__.py
├── apps.py
├── exceptions.py                 # ApplicationError & custom_exception_handler
├── models.py                     # BaseModel (UUID PK + timestamps)
├── pagination.py                 # StandardPagination + get_paginated_response
├── permissions.py                # IsAdminUser
├── repositories/
│   ├── __init__.py
│   └── base.py                   # BaseRepository[ModelT]
├── services/
│   ├── __init__.py
│   ├── cache.py                  # CacheService
│   └── model_update.py           # model_update helper with update_fields
└── api/
    ├── __init__.py
    ├── urls.py
    └── views.py                  # HealthCheckAPI & ReadinessCheckAPI
```

## `apps/core/models.py`

```python
import uuid

from django.db import models


class BaseModel(models.Model):
    """Abstract base model providing a UUID primary key and indexed audit timestamps."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(db_index=True, auto_now_add=True)
    updated_at = models.DateTimeField(db_index=True, auto_now=True)

    class Meta:
        abstract = True
```

## `apps/core/repositories/base.py`

```python
import uuid
from collections.abc import Sequence
from typing import Any

from django.db.models import Model, QuerySet


class BaseRepository[ModelT: Model]:
    """Generic 1:1 base repository encapsulating common ORM access patterns."""

    model: type[ModelT]

    def get_queryset(self) -> QuerySet[ModelT]:
        """Return base queryset for the model. Override in subclasses for default joins."""
        return self.model.objects.all()

    def get_by_id(
        self,
        *,
        object_id: uuid.UUID | str,
        for_update: bool = False,
    ) -> ModelT | None:
        """Retrieve a single model instance by primary key, optionally acquiring a row lock."""
        qs = self.get_queryset()
        if for_update:
            qs = qs.select_for_update()
        try:
            return qs.get(pk=object_id)
        except self.model.DoesNotExist:
            return None

    def create(self, **kwargs: Any) -> ModelT:  # noqa: ANN401
        """Validate with full_clean and persist a new model instance."""
        instance = self.model(**kwargs)
        instance.full_clean()
        instance.save()
        return instance

    def save(
        self,
        *,
        instance: ModelT,
        update_fields: Sequence[str] | None = None,
    ) -> ModelT:
        """Validate and persist changes on an existing instance."""
        instance.full_clean()
        if update_fields is not None:
            fields_to_save = list(dict.fromkeys([*update_fields, "updated_at"]))
            instance.save(update_fields=fields_to_save)
        else:
            instance.save()
        return instance

    def delete(self, *, instance: ModelT) -> None:
        """Delete the given model instance."""
        instance.delete()

    def exists(self, **filters: Any) -> bool:  # noqa: ANN401
        """Return True if at least one row matches the provided filters."""
        return self.get_queryset().filter(**filters).exists()
```

## `apps/core/services/model_update.py` (HackSoftware `model_update` Pattern)

```python
from collections.abc import Sequence
from typing import Any

from django.db import models


def model_update[ModelT: models.Model](
    *,
    instance: ModelT,
    fields: Sequence[str],
    data: dict[str, Any],
    auto_updated_at: bool = True,
) -> tuple[ModelT, bool]:
    """Update whitelisted fields on a model instance only when values actually change."""
    has_updated = False
    update_fields: list[str] = []

    for field in fields:
        if field not in data:
            continue

        new_value = data[field]
        if getattr(instance, field) != new_value:
            setattr(instance, field, new_value)
            has_updated = True
            update_fields.append(field)

    if has_updated:
        if auto_updated_at and hasattr(instance, "updated_at"):
            update_fields.append("updated_at")
        instance.full_clean()
        instance.save(update_fields=update_fields)

    return instance, has_updated
```

## `apps/core/pagination.py`

```python
from collections import OrderedDict
from typing import Any

from rest_framework.pagination import PageNumberPagination
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import Serializer
from rest_framework.views import APIView


class StandardPagination(PageNumberPagination):
    """Consistent page-number pagination with client-bounded page size."""

    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100

    def get_paginated_response(self, data: list[Any]) -> Response:
        assert self.page is not None
        page_size = (
            self.get_page_size(self.request) if self.request is not None else None
        ) or self.page_size
        return Response(
            OrderedDict(
                [
                    ("count", self.page.paginator.count),
                    ("page_size", page_size),
                    ("current_page", self.page.number),
                    ("total_pages", self.page.paginator.num_pages),
                    ("next", self.get_next_link()),
                    ("previous", self.get_previous_link()),
                    ("results", data),
                ]
            )
        )

    def get_paginated_response_schema(self, schema: dict[str, Any]) -> dict[str, Any]:
        return {
            "type": "object",
            "required": [
                "count",
                "page_size",
                "current_page",
                "total_pages",
                "results",
            ],
            "properties": {
                "count": {"type": "integer", "example": 42},
                "page_size": {"type": "integer", "example": self.page_size},
                "current_page": {"type": "integer", "example": 1},
                "total_pages": {"type": "integer", "example": 3},
                "next": {"type": "string", "nullable": True, "format": "uri"},
                "previous": {"type": "string", "nullable": True, "format": "uri"},
                "results": schema,
            },
        }


def get_paginated_response(
    *,
    pagination_class: type[PageNumberPagination],
    serializer_class: type[Serializer[Any]],
    queryset: Any,
    request: Request,
    view: APIView,
) -> Response:
    """Paginate queryset with a custom pagination_class inside plain APIViews."""
    paginator = pagination_class()
    page = paginator.paginate_queryset(queryset, request, view=view)
    if page is not None:
        serializer = serializer_class(page, many=True, context={"request": request})
        return paginator.get_paginated_response(serializer.data)

    serializer = serializer_class(queryset, many=True, context={"request": request})
    return Response(data=serializer.data)
```

## `apps/core/services/cache.py` & `apps/core/permissions.py`

- **`CacheService`**: Thin injectable class wrapping `django.core.cache.cache` (`get`, `set`, `delete`, `get_or_set`, `delete_many`) so services declare `cache_service: CacheService | None = None` in `__init__`.
- **`IsAdminUser`**: Subclass `BasePermission` returning `bool(request.user and request.user.is_authenticated and getattr(request.user, "is_staff", False))` with a clear `message` attribute.

## `apps/core/api/views.py` (Liveness & Readiness Probes)

Set `permission_classes = [AllowAny]`, `authentication_classes = []`, and `throttle_classes = []` on both probes so container/load-balancer healthchecks never receive `429 Too Many Requests`:

- `HealthCheckAPI` (`GET /health/`): returns `{"status": "ok"}`.
- `ReadinessCheckAPI` (`GET /ready/`): verifies database connectivity (`connections["default"].cursor()` executing `SELECT 1`) and Redis cache ping/roundtrip, returning `200` (`{"status": "ready"}`) or `503` (`{"status": "unavailable"}`) without leaking credentials.
