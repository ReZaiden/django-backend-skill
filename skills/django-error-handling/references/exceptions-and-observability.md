# Exceptions, Logging & Sentry Reference

## 1. `apps/core/exceptions.py`

```python
from typing import Any

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404
from django.utils.translation import gettext_lazy as _
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.serializers import as_serializer_error
from rest_framework.views import exception_handler


class ApplicationError(Exception):
    """Base domain exception normalized into the unified API error response."""

    def __init__(
        self,
        message: str = _("An unexpected application error occurred."),
        extra: dict[str, Any] | None = None,
        status_code: int = status.HTTP_400_BAD_REQUEST,
    ) -> None:
        self.message = str(message)
        self.extra = extra or {}
        self.status_code = status_code
        super().__init__(self.message)


class AuthenticationRequiredError(ApplicationError):
    def __init__(self, message: str = _("Authentication credentials were not provided.")) -> None:
        super().__init__(message=message, status_code=status.HTTP_401_UNAUTHORIZED)


class PermissionDeniedError(ApplicationError):
    def __init__(self, message: str = _("You do not have permission to perform this action.")) -> None:
        super().__init__(message=message, status_code=status.HTTP_403_FORBIDDEN)


class ResourceNotFoundError(ApplicationError):
    def __init__(self, message: str = _("Requested resource was not found.")) -> None:
        super().__init__(message=message, status_code=status.HTTP_404_NOT_FOUND)


class ConflictError(ApplicationError):
    def __init__(self, message: str = _("Request conflicts with the current resource state.")) -> None:
        super().__init__(message=message, status_code=status.HTTP_409_CONFLICT)


DRF_DEFAULT_MESSAGES_MAP: dict[str, str] = {
    "not_authenticated": str(_("Authentication credentials were not provided.")),
    "authentication_failed": str(_("Invalid authentication credentials.")),
    "permission_denied": str(_("You do not have permission to perform this action.")),
    "not_found": str(_("Resource not found.")),
    "method_not_allowed": str(_("HTTP method is not allowed on this endpoint.")),
    "throttled": str(_("Too many requests. Please try again later.")),
    "parse_error": str(_("Malformed request payload.")),
    "invalid": str(_("Validation failed.")),
}


def custom_exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    """Normalize ApplicationError, Django validation/404, and DRF exceptions."""
    if isinstance(exc, ApplicationError):
        return Response(
            {"message": exc.message, "extra": exc.extra},
            status=exc.status_code,
        )

    if isinstance(exc, DjangoValidationError):
        exc = exceptions.ValidationError(as_serializer_error(exc))
    elif isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, DjangoPermissionDenied):
        exc = exceptions.PermissionDenied()

    response = exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(exc, exceptions.ValidationError):
        return Response(
            {
                "message": DRF_DEFAULT_MESSAGES_MAP["invalid"],
                "extra": {"fields": response.data},
            },
            status=response.status_code,
        )

    extra: dict[str, Any] = {}
    wait = getattr(exc, "wait", None)
    if isinstance(exc, exceptions.Throttled) and wait is not None:
        extra["retry_after_seconds"] = int(wait)

    default_code = getattr(exc, "default_code", "")
    fallback_detail = (
        response.data.get("detail") if isinstance(response.data, dict) else str(response.data)
    )
    message = DRF_DEFAULT_MESSAGES_MAP.get(str(default_code), str(fallback_detail))

    return Response(
        {"message": message, "extra": extra},
        status=response.status_code,
        headers=response.headers,
    )
```

---

## 2. Request ID Middleware & Structured JSON Logging

### `apps/core/middleware.py`

```python
import contextvars
import uuid
from collections.abc import Callable

from django.http import HttpRequest, HttpResponse

_request_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")


def get_current_request_id() -> str:
    return _request_id_ctx.get()


class RequestIDMiddleware:
    """Attach a correlation ID to every HTTP request and log context."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        incoming_id = request.headers.get("X-Request-ID", "").strip()
        request_id = incoming_id[:64] if incoming_id else str(uuid.uuid4())
        token = _request_id_ctx.set(request_id)
        try:
            response = self.get_response(request)
            response["X-Request-ID"] = request_id
            return response
        finally:
            _request_id_ctx.reset(token)
```

### `config/settings/logging.py`

- Use a `logging.Filter` injecting `record.request_id = get_current_request_id()`.
- Format production logs as JSON (`timestamp`, `level`, `logger`, `request_id`, `message`, `exc_info`) to `sys.stdout` so container platforms (Docker/Kubernetes/ELK/Loki) parse fields automatically.
- Never log raw `request.body`, `Authorization` headers, passwords, session cookies, or API secrets.

---

## 3. Feature-Flagged Sentry Integration (`config/settings/sentry.py`)

Add `"sentry-sdk[django,celery]>=2.20,<3.0"` to `pyproject.toml` dependencies when enabling Sentry:

```python
from typing import Any

from config.env import env

SENTRY_DSN = env.str("SENTRY_DSN", default="")

if SENTRY_DSN:
    import sentry_sdk
    from sentry_sdk.integrations.celery import CeleryIntegration
    from sentry_sdk.integrations.django import DjangoIntegration

    SENSITIVE_KEYS = frozenset({"password", "token", "secret", "api_key", "authorization"})

    def _scrub_event(event: dict[str, Any], hint: dict[str, Any]) -> dict[str, Any]:
        request_data = event.get("request")
        if isinstance(request_data, dict):
            headers = request_data.get("headers")
            if isinstance(headers, dict):
                for key in list(headers):
                    if key.lower() in SENSITIVE_KEYS:
                        headers[key] = "[Filtered]"
        return event

    sentry_sdk.init(
        dsn=SENTRY_DSN,
        environment=env.str("SENTRY_ENVIRONMENT", default="production"),
        integrations=[DjangoIntegration(), CeleryIntegration()],
        traces_sample_rate=env.float("SENTRY_TRACES_SAMPLE_RATE", default=0.1),
        profile_session_sample_rate=env.float("SENTRY_PROFILE_SESSION_SAMPLE_RATE", default=0.1),
        profile_lifecycle="trace",
        send_default_pii=False,
        before_send=_scrub_event,
    )
```
