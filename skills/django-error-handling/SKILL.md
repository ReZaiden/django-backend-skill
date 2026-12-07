---
name: django-error-handling
description: >-
  Implement the standardized ApplicationError hierarchy, DRF + Django
  custom_exception_handler normalizing errors to {"message", "extra"},
  structured JSON logging with Request ID correlation, Sentry scrubbing,
  and the English-code vs localizable-API-message boundary. Use when adding
  domain exceptions, exception handlers, logging, or error tracking.
---

# Django Error Handling & Observability

Every client-facing API failure must return one predictable JSON contract while keeping internal logs, comments, and developer diagnostics cleanly structured in English.

## Unified API Error Contract

All domain and framework errors normalize to:

```json
{
  "message": "Human-readable error summary.",
  "extra": {}
}
```

For serializer or model validation errors, field details live under `extra.fields`:

```json
{
  "message": "Validation failed.",
  "extra": {
    "fields": {
      "email": ["Enter a valid email address."]
    }
  }
}
```

## Rules

1. **Domain Exception Hierarchy (`exceptions.py`)**:
   - Define `ApplicationError(Exception)` in `apps/core/exceptions.py` accepting `message: str`, `extra: dict[str, Any] | None = None`, and `status_code: int = 400`.
   - Create an app-level base class per domain (e.g., `OrderError(ApplicationError)`) and specific subclasses (`OrderNotFoundError`, `OrderAlreadyPaidError`) in `apps/<domain>/exceptions.py`.
   - Services raise `ApplicationError` subclasses—never `Http404`, raw DRF `APIException`, or generic `ValueError` for expected domain failure modes.
2. **Central `custom_exception_handler`**:
   - Intercept `ApplicationError` directly and serialize `{"message": exc.message, "extra": exc.extra or {}}` with `exc.status_code`.
   - Translate `django.core.exceptions.ValidationError` -> DRF `ValidationError(as_serializer_error(exc))`, `django.http.Http404` -> DRF `NotFound()`, and `django.core.exceptions.PermissionDenied` -> DRF `PermissionDenied()`.
   - Normalize DRF exceptions (`NotAuthenticated`, `AuthenticationFailed`, `PermissionDenied`, `NotFound`, `Throttled`, `ValidationError`) via a central `DRF_DEFAULT_MESSAGES_MAP`.
   - Return `None` for unhandled server exceptions (`500`) so Django logging and Sentry capture real bugs without silently swallowing them.
3. **Language & Localization Boundary**:
   - **Code, comments, docstrings, and logs**: strictly **English**.
   - **API-facing messages**: default to clean English; keep all user-facing messages (`ApplicationError.message`, `DRF_DEFAULT_MESSAGES_MAP`, serializer `error_messages`) isolated at the boundary so projects targeting other locales can translate via Django `gettext_lazy` or a central message map without touching business logic.
4. **Structured Logging & Correlation**:
   - Attach a `RequestIDMiddleware` injecting `X-Request-ID` into response headers and log records.
   - Emit structured JSON logs to `stdout` in production (`config/settings/logging.py`), and scrub tokens, passwords, and cookies in Sentry's `before_send`.

## Detailed Reference

- Complete `ApplicationError`, `custom_exception_handler`, `RequestIDMiddleware`, `config/settings/logging.py`, and Sentry scrubbing implementation: [references/exceptions-and-observability.md](./references/exceptions-and-observability.md)

## Verification

```bash
uv run ruff check apps/core/exceptions.py
uv run pyright apps/core/exceptions.py
uv run pytest apps/core/tests/test_exceptions.py
```
