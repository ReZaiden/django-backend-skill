# Filtering, Pagination & Advanced Serialization

## 1. End-to-End List Endpoint (`FilterSerializer` + `FilterSet` + `StandardPagination`)

### Repository (`apps/orders/repositories/orders.py`)

```python
from typing import Any

import django_filters
from django.db.models import QuerySet

from apps.core.repositories.base import BaseRepository
from apps.orders.models import Order


class OrderFilterSet(django_filters.FilterSet):
    """Declarative query filters owned by the Repository layer."""

    created_after = django_filters.IsoDateTimeFilter(field_name="created_at", lookup_expr="gte")
    created_before = django_filters.IsoDateTimeFilter(field_name="created_at", lookup_expr="lte")

    class Meta:
        model = Order
        fields = ("status", "is_paid")


class OrderRepository(BaseRepository[Order]):
    model = Order

    def list_filtered(
        self,
        *,
        user_id: str,
        filters: dict[str, Any] | None = None,
    ) -> QuerySet[Order]:
        base_qs = (
            self.get_queryset()
            .filter(user_id=user_id)
            .select_related("user")
            .order_by("-created_at")
        )
        return OrderFilterSet(data=filters or {}, queryset=base_qs).qs
```

### Service (`apps/orders/services/orders.py`)

```python
class OrderService:
    def __init__(self, order_repo: OrderRepository | None = None) -> None:
        self.order_repo = order_repo or OrderRepository()

    def list_user_orders(
        self,
        *,
        user_id: str,
        filters: dict[str, Any] | None = None,
    ) -> QuerySet[Order]:
        return self.order_repo.list_filtered(user_id=user_id, filters=filters)
```

### API View & FilterSerializer (`apps/orders/api/views.py`)

```python
from typing import Any, cast

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.pagination import StandardPagination, get_paginated_response
from apps.orders.constants import OrderStatus
from apps.orders.services import OrderService
from apps.users.models import User


class OrderFilterSerializer(serializers.Serializer):
    """Validate incoming query parameters before passing to Service -> Repository."""

    status = serializers.ChoiceField(choices=OrderStatus.choices, required=False)
    is_paid = serializers.BooleanField(allow_null=True, required=False, default=None)
    created_after = serializers.DateTimeField(required=False)
    created_before = serializers.DateTimeField(required=False)


class OrderListOutputSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    status = serializers.CharField(read_only=True)
    is_paid = serializers.BooleanField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


class OrderListApi(APIView):
    permission_classes = [IsAuthenticated]

    def __init__(self, order_service: OrderService | None = None, **kwargs: Any) -> None:  # noqa: ANN401
        super().__init__(**kwargs)
        self.order_service = order_service or OrderService()

    @extend_schema(
        tags=["Orders"],
        summary="List authenticated user's orders",
        parameters=[OrderFilterSerializer],
        responses={200: OrderListOutputSerializer(many=True)},
    )
    def get(self, request: Request, version: str = "v1") -> Response:
        filter_serializer = OrderFilterSerializer(data=request.query_params)
        filter_serializer.is_valid(raise_exception=True)
        filters = {
            k: v
            for k, v in cast(dict[str, Any], filter_serializer.validated_data).items()
            if v is not None
        }

        user = cast(User, request.user)
        orders = self.order_service.list_user_orders(user_id=str(user.id), filters=filters)

        return get_paginated_response(
            pagination_class=StandardPagination,
            serializer_class=OrderListOutputSerializer,
            queryset=orders,
            request=request,
            view=self,
        )
```

> Note: Always use `BooleanField(allow_null=True, required=False, default=None)` for optional boolean query parameters—a plain `BooleanField(required=False)` silently defaults to `False`, and `NullBooleanField` is deprecated in DRF.

---

## 2. `inline_serializer` Utility (`apps/core/serializers.py`)

Adapted from HackSoftware's `inline_serializer` to build clean nested serializers without single-use class clutter:

```python
from typing import Any

from rest_framework import serializers


def _create_serializer_class(
    name: str,
    fields: dict[str, serializers.Field],
) -> type[serializers.Serializer[Any]]:
    return type(name, (serializers.Serializer,), fields)


def inline_serializer(
    *,
    fields: dict[str, serializers.Field],
    data: Any = None,  # noqa: ANN401
    **kwargs: Any,  # noqa: ANN401
) -> serializers.Serializer[Any]:
    """Build an inline DRF serializer instance for nested input/output schemas."""
    serializer_class = _create_serializer_class(name="InlineSerializer", fields=fields)
    if data is not None:
        return serializer_class(data=data, **kwargs)
    return serializer_class(**kwargs)
```

Usage inside an output or input serializer:

```python
class InvoiceDetailOutputSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    line_items = inline_serializer(
        many=True,
        read_only=True,
        fields={
            "description": serializers.CharField(),
            "amount": serializers.DecimalField(max_digits=10, decimal_places=2),
        },
    )
```

---

## 3. Advanced N+1-Free Output Assembly

When an endpoint combines data across multiple models or Redis caches where a naive serializer causes N+1 queries:

1. Let the Service fetch the primary page of entities (plus any batch lookup maps from Repositories/CacheService) and return a typed `@dataclass(frozen=True)` view result or annotated objects.
2. Never run database queries or `CacheService.get()` inside `SerializerMethodField` per-item loops—batch lookup by `ids` once before serializing.
