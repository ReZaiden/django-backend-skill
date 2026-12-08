#!/usr/bin/env python3
"""Scaffold a modular Django app following the APIView -> Service -> Repository -> Model standard."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

APP_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")
ENTITY_NAME_RE = re.compile(r"^[A-Z][A-Za-z0-9]*$")


def to_pascal_case(snake: str) -> str:
    """Convert snake_case app name into a singular-ish PascalCase entity name."""
    parts = [part for part in snake.split("_") if part]
    pascal = "".join(part.capitalize() for part in parts)
    if len(pascal) > 3 and pascal.endswith("ies"):
        return f"{pascal[:-3]}y"
    if len(pascal) > 2 and pascal.endswith("s") and not pascal.endswith("ss"):
        return pascal[:-1]
    return pascal


def to_snake_case(pascal: str) -> str:
    """Convert PascalCase identifier to snake_case."""
    step1 = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", pascal)
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", step1).lower()


def pluralize_snake(snake: str) -> str:
    """Return simple plural snake_case file stem for repository and service modules."""
    if snake.endswith("y") and len(snake) > 1 and snake[-2] not in "aeiou":
        return f"{snake[:-1]}ies"
    if snake.endswith(("s", "x", "z", "ch", "sh")):
        return f"{snake}es"
    return f"{snake}s"


def build_files(
    *,
    app_name: str,
    entity_name: str,
    base_pkg: str,
    with_integrations: bool,
) -> dict[str, str]:
    """Generate relative file paths and contents for the scaffolded Django app."""
    entity_snake = to_snake_case(entity_name)
    entity_plural = pluralize_snake(entity_snake)
    app_pascal = "".join(part.capitalize() for part in app_name.split("_"))
    pkg = f"{base_pkg}.{app_name}" if base_pkg else app_name

    files: dict[str, str] = {
        "__init__.py": "",
        "apps.py": f'''from django.apps import AppConfig


class {app_pascal}Config(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "{pkg}"

    def ready(self) -> None:
        import {pkg}.signals  # noqa: F401
''',
        "constants.py": f'''from typing import Final

from django.db import models


class {entity_name}Status(models.TextChoices):
    """Lifecycle states for {entity_name}."""

    DRAFT = "draft", "Draft"
    ACTIVE = "active", "Active"
    ARCHIVED = "archived", "Archived"


CACHE_TTL_{entity_snake.upper()}_SECONDS: Final[int] = 300
''',
        "exceptions.py": f'''from typing import Any

from rest_framework import status

from apps.core.exceptions import ApplicationError


class {entity_name}Error(ApplicationError):
    """Base exception for all {app_name} domain errors."""

    def __init__(
        self,
        message: str = "An error occurred while processing the {entity_snake}.",
        extra: dict[str, Any] | None = None,
        status_code: int = status.HTTP_400_BAD_REQUEST,
    ) -> None:
        super().__init__(message=message, extra=extra, status_code=status_code)


class {entity_name}NotFoundError({entity_name}Error):
    """Raised when a requested {entity_snake} cannot be found."""

    def __init__(
        self,
        message: str = "{entity_name} not found.",
        extra: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            extra=extra,
            status_code=status.HTTP_404_NOT_FOUND,
        )
''',
        "signals.py": '''"""Domain signals and decoupled cache/async receivers."""
''',
        "tasks.py": f'''import logging

from celery import Task, shared_task
from celery.exceptions import SoftTimeLimitExceeded

logger = logging.getLogger(__name__)


def _{entity_snake}_sync_task_failure(
    self: Task,
    exc: Exception,
    task_id: str,
    args: tuple[object, ...],
    kwargs: dict[str, object],
    einfo: object,
) -> None:
    """Handle permanent failure after retries are exhausted."""
    logger.error(
        "{entity_name} sync task %s permanently failed: %s",
        task_id,
        exc,
    )


def _{entity_snake}_sync_task(self: Task, {entity_snake}_id: str) -> str:
    """Two-phase Celery worker delegating work to the domain service."""
    from {pkg}.services import {entity_name}Service

    service = {entity_name}Service()
    try:
        service.get_or_raise({entity_snake}_id={entity_snake}_id)
        return f"Processed {entity_snake} {{{entity_snake}_id}}"
    except SoftTimeLimitExceeded:
        logger.error("Task exceeded soft time limit for {entity_snake} %s", {entity_snake}_id)
        return f"Timed out: {{{entity_snake}_id}}"
    except Exception as exc:
        logger.exception("Unexpected error processing {entity_snake} %s: %s", {entity_snake}_id, exc)
        raise self.retry(exc=exc) from exc


{entity_snake}_sync_task: Task = shared_task(
    bind=True,
    name="{pkg}.tasks.{entity_snake}_sync_task",
    queue="default",
    acks_late=True,
    max_retries=3,
    default_retry_delay=60,
    retry_backoff=True,
    retry_jitter=True,
    on_failure=_{entity_snake}_sync_task_failure,
)(_{entity_snake}_sync_task)
''',
        "models/__init__.py": f'''from {pkg}.models.{entity_snake} import {entity_name}

__all__ = ["{entity_name}"]
''',
        f"models/{entity_snake}.py": f'''from django.db import models

from apps.core.models import BaseModel
from {pkg}.constants import {entity_name}Status


class {entity_name}(BaseModel):
    """Domain entity for {app_name}."""

    name = models.CharField(max_length=255)
    status = models.CharField(
        max_length=20,
        choices={entity_name}Status.choices,
        default={entity_name}Status.DRAFT,
        db_index=True,
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.name
''',
        "repositories/__init__.py": f'''from {pkg}.repositories.{entity_plural} import {entity_name}Repository

__all__ = ["{entity_name}Repository"]
''',
        f"repositories/{entity_plural}.py": f'''from django.db.models import QuerySet

from apps.core.repositories.base import BaseRepository
from {pkg}.models import {entity_name}


class {entity_name}Repository(BaseRepository[{entity_name}]):
    """1:1 repository encapsulating ORM queries for {entity_name}."""

    model = {entity_name}

    def list_active(self) -> QuerySet[{entity_name}]:
        return self.get_queryset().order_by("-created_at")
''',
        "services/__init__.py": f'''from {pkg}.services.{entity_plural} import {entity_name}Service

__all__ = ["{entity_name}Service"]
''',
        f"services/{entity_plural}.py": f'''from typing import Any

from django.db import transaction
from django.db.models import QuerySet

from apps.core.services.model_update import model_update
from {pkg}.exceptions import {entity_name}NotFoundError
from {pkg}.models import {entity_name}
from {pkg}.repositories import {entity_name}Repository


class {entity_name}Service:
    """Service coordinating {entity_name} business workflows."""

    def __init__(
        self,
        {entity_snake}_repo: {entity_name}Repository | None = None,
    ) -> None:
        self.{entity_snake}_repo = {entity_snake}_repo or {entity_name}Repository()

    def list_{entity_plural}(self) -> QuerySet[{entity_name}]:
        return self.{entity_snake}_repo.list_active()

    def get_or_raise(self, *, {entity_snake}_id: str) -> {entity_name}:
        instance = self.{entity_snake}_repo.get_by_id(object_id={entity_snake}_id)
        if instance is None:
            raise {entity_name}NotFoundError()
        return instance

    @transaction.atomic
    def create_{entity_snake}(self, *, name: str) -> {entity_name}:
        return self.{entity_snake}_repo.create(name=name.strip())

    @transaction.atomic
    def update_{entity_snake}(
        self,
        *,
        {entity_snake}_id: str,
        data: dict[str, Any],
    ) -> {entity_name}:
        instance = self.{entity_snake}_repo.get_by_id(
            object_id={entity_snake}_id,
            for_update=True,
        )
        if instance is None:
            raise {entity_name}NotFoundError()

        updated, _ = model_update(
            instance=instance,
            fields=["name", "status"],
            data=data,
        )
        return updated
''',
        "api/__init__.py": "",
        "api/serializers.py": f'''from rest_framework import serializers

from {pkg}.constants import {entity_name}Status
from {pkg}.models import {entity_name}


class {entity_name}CreateInputSerializer(serializers.Serializer):
    """Validate payload for creating a {entity_name}."""

    name = serializers.CharField(max_length=255)


class {entity_name}UpdateInputSerializer(serializers.Serializer):
    """Validate payload for updating a {entity_name}."""

    name = serializers.CharField(max_length=255, required=False)
    status = serializers.ChoiceField(choices={entity_name}Status.choices, required=False)


class {entity_name}OutputSerializer(serializers.ModelSerializer[{entity_name}]):
    """Serialize {entity_name} fields for API responses."""

    class Meta:
        model = {entity_name}
        fields = ("id", "name", "status", "created_at", "updated_at")
        read_only_fields = fields
''',
        "api/views.py": f'''from typing import Any, cast

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.pagination import StandardPagination, get_paginated_response
from {pkg}.api.serializers import (
    {entity_name}CreateInputSerializer,
    {entity_name}OutputSerializer,
    {entity_name}UpdateInputSerializer,
)
from {pkg}.services import {entity_name}Service


class {entity_name}ListApi(APIView):
    """List {entity_plural}."""

    permission_classes = [IsAuthenticated]

    def __init__(
        self,
        {entity_snake}_service: {entity_name}Service | None = None,
        **kwargs: Any,  # noqa: ANN401
    ) -> None:
        super().__init__(**kwargs)
        self.{entity_snake}_service = {entity_snake}_service or {entity_name}Service()

    @extend_schema(
        tags=["{app_pascal}"],
        summary="List {entity_plural}",
        responses={{200: {entity_name}OutputSerializer(many=True)}},
    )
    def get(self, request: Request, version: str = "v1") -> Response:
        queryset = self.{entity_snake}_service.list_{entity_plural}()
        return get_paginated_response(
            pagination_class=StandardPagination,
            serializer_class={entity_name}OutputSerializer,
            queryset=queryset,
            request=request,
            view=self,
        )


class {entity_name}CreateApi(APIView):
    """Create a {entity_snake}."""

    permission_classes = [IsAuthenticated]

    def __init__(
        self,
        {entity_snake}_service: {entity_name}Service | None = None,
        **kwargs: Any,  # noqa: ANN401
    ) -> None:
        super().__init__(**kwargs)
        self.{entity_snake}_service = {entity_snake}_service or {entity_name}Service()

    @extend_schema(
        tags=["{app_pascal}"],
        summary="Create {entity_snake}",
        request={entity_name}CreateInputSerializer,
        responses={{201: {entity_name}OutputSerializer}},
    )
    def post(self, request: Request, version: str = "v1") -> Response:
        serializer = {entity_name}CreateInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = cast(dict[str, Any], serializer.validated_data)

        instance = self.{entity_snake}_service.create_{entity_snake}(name=validated["name"])
        return Response({entity_name}OutputSerializer(instance).data, status=status.HTTP_201_CREATED)


class {entity_name}DetailApi(APIView):
    """Retrieve a single {entity_snake}."""

    permission_classes = [IsAuthenticated]

    def __init__(
        self,
        {entity_snake}_service: {entity_name}Service | None = None,
        **kwargs: Any,  # noqa: ANN401
    ) -> None:
        super().__init__(**kwargs)
        self.{entity_snake}_service = {entity_snake}_service or {entity_name}Service()

    @extend_schema(
        tags=["{app_pascal}"],
        summary="Retrieve {entity_snake}",
        responses={{200: {entity_name}OutputSerializer}},
    )
    def get(self, request: Request, {entity_snake}_id: str, version: str = "v1") -> Response:
        instance = self.{entity_snake}_service.get_or_raise({entity_snake}_id={entity_snake}_id)
        return Response({entity_name}OutputSerializer(instance).data, status=status.HTTP_200_OK)


class {entity_name}UpdateApi(APIView):
    """Update a {entity_snake}."""

    permission_classes = [IsAuthenticated]

    def __init__(
        self,
        {entity_snake}_service: {entity_name}Service | None = None,
        **kwargs: Any,  # noqa: ANN401
    ) -> None:
        super().__init__(**kwargs)
        self.{entity_snake}_service = {entity_snake}_service or {entity_name}Service()

    @extend_schema(
        tags=["{app_pascal}"],
        summary="Update {entity_snake}",
        request={entity_name}UpdateInputSerializer,
        responses={{200: {entity_name}OutputSerializer}},
    )
    def patch(self, request: Request, {entity_snake}_id: str, version: str = "v1") -> Response:
        serializer = {entity_name}UpdateInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated = cast(dict[str, Any], serializer.validated_data)

        instance = self.{entity_snake}_service.update_{entity_snake}(
            {entity_snake}_id={entity_snake}_id,
            data=validated,
        )
        return Response({entity_name}OutputSerializer(instance).data, status=status.HTTP_200_OK)
''',
        "api/urls.py": f'''from django.urls import path

from {pkg}.api.views import (
    {entity_name}CreateApi,
    {entity_name}DetailApi,
    {entity_name}ListApi,
    {entity_name}UpdateApi,
)

app_name = "{app_name}"

urlpatterns = [
    path("", {entity_name}ListApi.as_view(), name="{entity_snake}-list"),
    path("create/", {entity_name}CreateApi.as_view(), name="{entity_snake}-create"),
    path("<uuid:{entity_snake}_id>/", {entity_name}DetailApi.as_view(), name="{entity_snake}-detail"),
    path(
        "<uuid:{entity_snake}_id>/update/",
        {entity_name}UpdateApi.as_view(),
        name="{entity_snake}-update",
    ),
]
''',
        "admin/__init__.py": f'''from {pkg}.admin.{entity_snake} import {entity_name}Admin

__all__ = ["{entity_name}Admin"]
''',
        f"admin/{entity_snake}.py": f'''from django.contrib import admin

from {pkg}.models import {entity_name}


@admin.register({entity_name})
class {entity_name}Admin(admin.ModelAdmin):
    list_display = ("id", "name", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("name",)
    readonly_fields = ("id", "created_at", "updated_at")
''',
        "management/__init__.py": "",
        "management/commands/__init__.py": "",
        "migrations/__init__.py": "",
        "tests/__init__.py": "",
        "tests/conftest.py": f'''import pytest

from {pkg}.services import {entity_name}Service


@pytest.fixture
def {entity_snake}_service() -> {entity_name}Service:
    return {entity_name}Service()
''',
        "tests/factories.py": f'''from factory.django import DjangoModelFactory
from factory.faker import Faker

from {pkg}.constants import {entity_name}Status
from {pkg}.models import {entity_name}


class {entity_name}Factory(DjangoModelFactory):
    class Meta:
        model = {entity_name}

    name = Faker("sentence", nb_words=3)
    status = {entity_name}Status.DRAFT
''',
        "tests/test_models.py": f'''import pytest

from {pkg}.tests.factories import {entity_name}Factory


@pytest.mark.django_db
def test_{entity_snake}_str_returns_name():
    instance = {entity_name}Factory(name="Sample")
    assert str(instance) == "Sample"
''',
        "tests/test_repositories.py": f'''import pytest

from {pkg}.repositories import {entity_name}Repository
from {pkg}.tests.factories import {entity_name}Factory


@pytest.mark.django_db
def test_{entity_snake}_repository_get_by_id():
    instance = {entity_name}Factory()
    repo = {entity_name}Repository()

    fetched = repo.get_by_id(object_id=instance.id)
    assert fetched == instance
''',
        "tests/test_services.py": f'''import pytest

from {pkg}.exceptions import {entity_name}NotFoundError


@pytest.mark.django_db
def test_create_and_fetch_{entity_snake}({entity_snake}_service):
    created = {entity_snake}_service.create_{entity_snake}(name="Demo")
    fetched = {entity_snake}_service.get_or_raise({entity_snake}_id=str(created.id))
    assert fetched.id == created.id


@pytest.mark.django_db
def test_get_missing_{entity_snake}_raises({entity_snake}_service):
    with pytest.raises({entity_name}NotFoundError):
        {entity_snake}_service.get_or_raise({entity_snake}_id="00000000-0000-0000-0000-000000000000")
''',
        "tests/test_api.py": f'''import pytest
from django.urls import reverse
from rest_framework import status

from {pkg}.tests.factories import {entity_name}Factory


@pytest.mark.django_db
def test_{entity_snake}_list_requires_authentication(api_client):
    url = reverse("api-v1:{app_name}:{entity_snake}-list", kwargs={{"version": "v1"}})
    response = api_client.get(url)
    assert response.status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.django_db
def test_{entity_snake}_list_authenticated(auth_client):
    {entity_name}Factory.create_batch(2)
    url = reverse("api-v1:{app_name}:{entity_snake}-list", kwargs={{"version": "v1"}})
    response = auth_client.get(url)
    assert response.status_code == status.HTTP_200_OK
    assert response.data["count"] == 2
''',
        "tests/test_admin.py": f'''from django.contrib import admin

from {pkg}.models import {entity_name}


def test_{entity_snake}_is_registered_in_admin():
    assert {entity_name} in admin.site._registry
''',
        "tests/test_tasks.py": f'''from {pkg}.tasks import {entity_snake}_sync_task


def test_{entity_snake}_sync_task_is_registered():
    assert {entity_snake}_sync_task.name == "{pkg}.tasks.{entity_snake}_sync_task"
''',
    }

    if with_integrations:
        files["integrations/__init__.py"] = ""
        files["integrations/base.py"] = f'''from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class {entity_name}ExternalResult:
    external_id: str
    status: str


class {entity_name}ClientProtocol(Protocol):
    """Contract for external {entity_snake} provider adapters."""

    def fetch_status(self, *, external_id: str) -> {entity_name}ExternalResult: ...
'''
        files["integrations/client.py"] = f'''import httpx

from apps.core.exceptions import ApplicationError
from {pkg}.integrations.base import {entity_name}ExternalResult


class External{entity_name}ProviderError(ApplicationError):
    """Raised when the external provider request fails."""

    def __init__(self, message: str = "External provider unavailable.") -> None:
        super().__init__(message=message, status_code=503)


class Http{entity_name}Client:
    """HTTPX adapter enforcing explicit timeouts."""

    def __init__(self, *, base_url: str, timeout_seconds: float = 5.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = httpx.Timeout(timeout_seconds, connect=2.0)

    def fetch_status(self, *, external_id: str) -> {entity_name}ExternalResult:
        try:
            with httpx.Client(base_url=self.base_url, timeout=self.timeout) as client:
                response = client.get(f"/items/{{external_id}}")
                response.raise_for_status()
                payload = response.json()
        except httpx.HTTPError as exc:
            raise External{entity_name}ProviderError() from exc

        return {entity_name}ExternalResult(
            external_id=str(payload["id"]),
            status=str(payload["status"]),
        )
'''

    return files


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Scaffold a modular Django app matching the project architecture standard.",
    )
    parser.add_argument(
        "app_name",
        help="Lowercase snake_case Django app name (e.g. billing, catalog, orders).",
    )
    parser.add_argument(
        "--entity",
        help="Primary PascalCase model name (defaults to singularized PascalCase of app_name).",
    )
    parser.add_argument(
        "--base-dir",
        default="apps",
        help="Parent directory where the app package will be created (default: apps).",
    )
    parser.add_argument(
        "--package-prefix",
        default=None,
        help="Python import prefix (e.g. 'apps'). Inferred from --base-dir if omitted.",
    )
    parser.add_argument(
        "--with-integrations",
        action="store_true",
        help="Include an integrations/ package with httpx client & Protocol skeleton.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview files to create without writing to disk.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite existing files if the target directory already exists.",
    )
    return parser.parse_args(argv)


def _infer_base_pkg(base_dir: Path, override: str | None) -> str:
    if override is not None:
        return override.strip(".")
    if base_dir.is_absolute():
        return base_dir.name if base_dir.name.isidentifier() else "apps"
    valid_parts = [p for p in base_dir.parts if p not in {".", "..", ""}]
    return ".".join(valid_parts)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    app_name: str = args.app_name.strip()
    if not APP_NAME_RE.match(app_name):
        print(
            f"Error: app_name '{app_name}' must be lowercase snake_case (e.g. 'billing').",
            file=sys.stderr,
        )
        return 1

    entity_name: str = args.entity.strip() if args.entity else to_pascal_case(app_name)
    if not ENTITY_NAME_RE.match(entity_name):
        print(
            f"Error: entity '{entity_name}' must be PascalCase (e.g. 'Invoice').",
            file=sys.stderr,
        )
        return 1

    base_dir = Path(args.base_dir)
    target_dir = base_dir / app_name
    base_pkg = _infer_base_pkg(base_dir, args.package_prefix)
    pkg = f"{base_pkg}.{app_name}" if base_pkg else app_name

    files = build_files(
        app_name=app_name,
        entity_name=entity_name,
        base_pkg=base_pkg,
        with_integrations=args.with_integrations,
    )

    if args.dry_run:
        for rel_path in sorted(files):
            print(f"[DRY-RUN] {target_dir / rel_path}")
        return 0

    for rel_path, content in files.items():
        dest = target_dir / rel_path
        if dest.exists() and not args.force:
            print(
                f"Error: {dest} already exists (use --force to overwrite).",
                file=sys.stderr,
            )
            return 1

    for rel_path, content in files.items():
        dest = target_dir / rel_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")

    print(f"Scaffolded Django app '{app_name}' (entity: {entity_name}) at {target_dir}")
    print(f"Next steps: add '{pkg}' to INSTALLED_APPS and mount '{pkg}.api.urls'.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
