# OpenAPI (`drf-spectacular`), Versioning, Uploads & Idempotency

## 1. OpenAPI Schema Discipline (`drf-spectacular`)

Every `APIView` handler MUST include `@extend_schema`:

```python
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_field

@extend_schema(
    tags=["Catalog"],
    summary="Archive an item",
    description="Marks the item as archived. Idempotent if already archived.",
    request=None,
    responses={
        200: ItemOutputSerializer,
        400: OpenApiResponse(description="Normalized ApplicationError payload"),
        404: OpenApiResponse(description="Item not found"),
    },
)
def post(self, request: Request, item_id: str, version: str = "v1") -> Response:
    ...
```

- Always assign explicit domain `tags=["..."]` so Swagger/ReDoc never groups endpoints under `"default"`.
- For `SerializerMethodField`, attach `@extend_schema_field(OpenApiTypes.INT)` or type-annotate the `get_<field>` return type (`def get_item_count(self, obj: Order) -> int:`).
- Verify schema generation without warnings: `uv run python manage.py spectacular --validate --file /tmp/schema.yaml`.

---

## 2. URL Path Versioning (`config/urls.py`)

```python
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.core.api.views import HealthCheckAPI, ReadinessCheckAPI

v1_patterns = [
    path("auth/", include("apps.users.api.urls")),
    path("catalog/", include("apps.catalog.api.urls")),
]

urlpatterns = [
    path("health/", HealthCheckAPI.as_view(), name="health"),
    path("ready/", ReadinessCheckAPI.as_view(), name="ready"),
    path("api/<str:version>/", include((v1_patterns, "api-v1"))),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
]
```

> Guard `/api/schema/` and `/api/docs/` with `IsAdminUser` (or `DEBUG`-only mounting) in production if the API schema is private. Because routes sit under `api/<str:version>/`, every versioned `APIView` handler (`get`, `post`, `put`, `patch`, `delete`) MUST accept `version: str = "v1"`.

---

## 3. File Upload Flows

### Option A: Pass-Thru Validated Upload (Small Files)
- Use `parsers = [MultiPartParser, FormParser]` on the `APIView`.
- Validate size, extension, and magic bytes in the Service/validator before persisting to `STORAGES["default"]` (see `django-security-ops`).

### Option B: Direct-to-S3 Presigned Upload Flow (Large Files, HackSoftware Pattern)
Avoid tying up WSGI/Gunicorn workers with multi-megabyte uploads:
1. **`UploadStartApi` (`POST /uploads/start/`)**: Validates filename, content type, and size via `InputSerializer`, creates a `StoredFile` record (`status=PENDING`), generates a presigned S3 POST/PUT URL (via `boto3` inside `integrations/s3.py`), and returns `{"file_id": ..., "upload": presigned_data}`.
2. **Client uploads directly to S3/MinIO** using the signed policy (enforcing `content-length-range` and `Content-Type`).
3. **`UploadFinishApi` (`POST /uploads/finish/`)**: Verifies ownership and existence in S3 (`head_object`), transitions the record to `READY`, and triggers async post-processing via `transaction.on_commit(...)`.

---

## 4. `Idempotency-Key` Pattern for Sensitive `POST` Requests

Prevent duplicate orders, charges, or side effects when mobile/web clients retry timed-out `POST` requests:

1. Accept an optional or required `Idempotency-Key` request header (`UUID` string, max 128 chars).
2. Store `(user_id, endpoint_key, idempotency_key)` with a `UniqueConstraint` (or Redis lock + DB record) inside `transaction.atomic()`.
3. Compute a SHA-256 hash of the canonical request payload:
   - **First request**: execute Service workflow, persist `response_status` and `response_body`, and return the response.
   - **Duplicate with matching payload hash**: return the stored `response_status` and `response_body` without re-executing the mutation.
   - **Duplicate with different payload hash**: raise an `ApplicationError` with `status_code=409` (`"Idempotency key reused with different payload."`).
   - **Concurrent in-flight duplicate**: raise `409 Conflict` (`"Request with this Idempotency-Key is already in progress."`).
