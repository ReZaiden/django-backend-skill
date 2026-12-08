# Layer Templates & Skeletons

## 1. Repository (`apps/catalog/repositories/items.py`)

```python
from django.db.models import QuerySet

from apps.catalog.models import Item
from apps.core.repositories.base import BaseRepository


class ItemRepository(BaseRepository[Item]):
    """1:1 repository encapsulating all ORM queries for Item."""

    model = Item

    def get_queryset(self) -> QuerySet[Item]:
        return super().get_queryset().select_related("owner")

    def get_by_slug(self, *, slug: str) -> Item | None:
        return self.get_queryset().filter(slug=slug).first()

    def list_active(self) -> QuerySet[Item]:
        return self.get_queryset().filter(is_active=True).order_by("-created_at")
```

## 2. Class-Based Service with Constructor DI (`apps/catalog/services/items.py`)

```python
from decimal import Decimal
from typing import Any

from django.db import transaction

from apps.catalog.exceptions import ItemNotFoundError
from apps.catalog.models import Item
from apps.catalog.repositories import ItemRepository
from apps.core.services.cache import CacheService
from apps.core.services.model_update import model_update
from apps.users.models import User


class ItemService:
    """Business logic coordinating Item creation, updates, and retrieval."""

    def __init__(
        self,
        item_repo: ItemRepository | None = None,
        cache_service: CacheService | None = None,
    ) -> None:
        self.item_repo = item_repo or ItemRepository()
        self.cache_service = cache_service or CacheService()

    def get_item_or_raise(self, *, item_id: str) -> Item:
        item = self.item_repo.get_by_id(object_id=item_id)
        if item is None:
            raise ItemNotFoundError()
        return item

    @transaction.atomic
    def create_item(self, *, owner: User, title: str, price: Decimal) -> Item:
        item = self.item_repo.create(
            owner=owner,
            title=title.strip(),
            price=price,
        )
        transaction.on_commit(lambda: self.cache_service.delete(key="items:active"))
        return item

    @transaction.atomic
    def update_item(
        self,
        *,
        item_id: str,
        owner: User,
        data: dict[str, Any],
    ) -> Item:
        item = self.item_repo.get_by_id(object_id=item_id, for_update=True)
        if item is None or item.owner_id != owner.id:
            raise ItemNotFoundError()

        non_side_effect_fields = ["title", "price", "is_active"]
        item, has_updated = model_update(
            instance=item,
            fields=non_side_effect_fields,
            data=data,
        )
        if has_updated:
            transaction.on_commit(lambda: self.cache_service.delete(key="items:active"))
        return item
```

## 3. Thin `APIView` (`apps/catalog/api/views.py`)

```python
from typing import Any, cast

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.api.serializers import ItemCreateInputSerializer, ItemOutputSerializer
from apps.catalog.services import ItemService
from apps.users.models import User


class ItemCreateApi(APIView):
    """Create a new Item owned by the authenticated user."""

    permission_classes = [IsAuthenticated]

    def __init__(
        self,
        item_service: ItemService | None = None,
        **kwargs: Any,  # noqa: ANN401
    ) -> None:
        super().__init__(**kwargs)
        self.item_service = item_service or ItemService()

    @extend_schema(
        tags=["Catalog"],
        summary="Create an item",
        request=ItemCreateInputSerializer,
        responses={201: ItemOutputSerializer},
    )
    def post(self, request: Request, version: str = "v1") -> Response:
        serializer = ItemCreateInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = cast(dict[str, Any], serializer.validated_data)

        item = self.item_service.create_item(
            owner=cast(User, request.user),
            title=validated["title"],
            price=validated["price"],
        )
        return Response(
            ItemOutputSerializer(item).data,
            status=status.HTTP_201_CREATED,
        )
```

## 4. Modular Admin (`apps/catalog/admin/item.py`)

```python
from django.contrib import admin
from django.db.models import QuerySet
from django.http import HttpRequest

from apps.catalog.models import Item
from apps.catalog.services import ItemService


@admin.register(Item)
class ItemAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "owner", "price", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("title", "owner__email")
    autocomplete_fields = ("owner",)
    readonly_fields = ("id", "created_at", "updated_at")
    actions = ("archive_selected",)

    def get_queryset(self, request: HttpRequest) -> QuerySet[Item]:
        return super().get_queryset(request).select_related("owner")

    @admin.action(description="Archive selected items")
    def archive_selected(
        self,
        request: HttpRequest,
        queryset: QuerySet[Item],
    ) -> None:
        service = ItemService()
        count = service.archive_bulk(item_ids=list(queryset.values_list("id", flat=True)))
        self.message_user(request, f"Archived {count} items.")
```

## 5. Signals with `dispatch_uid` (`apps/catalog/signals.py` & `apps.py`)

```python
# apps/catalog/signals.py
from typing import Any

from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.catalog.models import Item
from apps.core.services.cache import CacheService


@receiver([post_save, post_delete], sender=Item, dispatch_uid="catalog_item_cache_invalidate")
def invalidate_item_cache(sender: type[Item], instance: Item, **kwargs: Any) -> None:  # noqa: ANN401
    cache_service = CacheService()
    transaction.on_commit(lambda: cache_service.delete(key=f"item:{instance.id}"))
```

```python
# apps/catalog/apps.py
from django.apps import AppConfig


class CatalogConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.catalog"

    def ready(self) -> None:
        import apps.catalog.signals  # noqa: F401
```

## 6. Standardized Management Command (`apps/<domain>/management/commands/<cmd>.py`)

Support predictable operational flags across projects:
- `--dry-run`: compute and log affected records without mutating state.
- `--all` / `--id <uuid>`: target all records or a specific item.
- `--force`: bypass idempotency guards when intentionally re-running.
- `--sync`: execute in-process instead of dispatching `.delay()` to Celery.
