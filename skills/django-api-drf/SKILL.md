---
name: django-api-drf
description: >-
  Build thin Django REST Framework APIView endpoints with strict Service DI,
  separate Input/Filter/Output serializers, django-filter via Repositories,
  StandardPagination, drf-spectacular OpenAPI schemas, URLPathVersioning,
  file uploads, and Idempotency-Key handling. Use when adding or updating API endpoints.
---

# Django REST Framework API Layer

APIs are a thin HTTP transport adapter around the Service layer. Keep views uniform, explicit, typed, and free of business or query logic.

## Core API Rules

1. **One `APIView` per Operation (`<Entity><Action>Api`)**:
   - Inherit `rest_framework.views.APIView`—never `ModelViewSet`, `GenericViewSet`, or DRF generic mixins.
   - Inject domain Services in `__init__(self, service: MyService | None = None, **kwargs: Any)`.
   - Never call Repositories or `Model.objects` inside `api/views.py` or `api/serializers.py`.
2. **Explicit Input, Filter, and Output Serializers (`api/serializers.py`)**:
   - Separate request validation (`*CreateInputSerializer`, `*UpdateInputSerializer`, `*FilterSerializer`) from response serialization (`*ListOutputSerializer`, `*DetailOutputSerializer`).
   - Avoid sharing serializers across different endpoints—reuse creates hidden coupling.
   - Mark output fields read-only (`read_only_fields = fields` on `ModelSerializer`, or use explicit `serializers.Serializer`).
   - Use `inline_serializer(...)` for ad-hoc nested structures without creating throwaway classes.
   - Never expose internal keys, secrets, raw upstream payloads, or private system IDs unless required by the client contract.
3. **Filtering & Pagination**:
   - Validate query parameters with a `*FilterSerializer` (use `BooleanField(allow_null=True, required=False, default=None)`, not deprecated `NullBooleanField`), pass `validated_data` to the Service -> Repository (`django_filters.FilterSet`), and paginate with `get_paginated_response(pagination_class=StandardPagination, ...)`.
4. **URL Routing & Versioning (`api/urls.py`, `config/urls.py`)**:
   - Mount apps under `api/<str:version>/<app_prefix>/` using `URLPathVersioning` (`ALLOWED_VERSIONS = ["v1"]`).
   - Always set `app_name = "<app>"` and use explicit `path(...)` routes with typed converters (`<uuid:item_id>`).
   - Build callback or media URLs dynamically via `request.build_absolute_uri(reverse(...))`—never invent hardcoded `BACKEND_BASE_URL` settings.
5. **Mandatory OpenAPI Annotations (`drf-spectacular`)**:
   - Decorate every endpoint handler with `@extend_schema(tags=["<Domain>"], summary=..., request=..., responses=...)` (or `@extend_schema_view`).
   - Annotate `SerializerMethodField` return types with `@extend_schema_field(...)` or Python return type hints.
6. **File Uploads & Idempotency**:
   - Use direct-to-S3 presigned POST/PUT (`start` + `finish`) for large files, or size/type-validated pass-thru upload for small files.
   - Support an `Idempotency-Key` header on sensitive mutation endpoints (`POST` creation/billing) to safely handle client retries.

## Detailed References

- Filtering (`FilterSerializer` + `FilterSet` + Repository), `inline_serializer`, `StandardPagination`, and N+1-free Advanced Serialization: [references/filtering-pagination-serialization.md](./references/filtering-pagination-serialization.md)
- `drf-spectacular`, `URLPathVersioning`, direct S3 vs pass-thru file uploads, and `Idempotency-Key`: [references/openapi-versioning-uploads.md](./references/openapi-versioning-uploads.md)

## Verification

```bash
uv run python manage.py spectacular --validate --file /tmp/schema.yaml
uv run ruff check apps/<domain>/api
uv run pyright apps/<domain>/api
uv run pytest apps/<domain>/tests/test_api.py
```
