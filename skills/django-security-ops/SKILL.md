---
name: django-security-ops
description: >-
  Apply Django and DRF production security hardening, object-level ownership
  authorization, rate limiting/throttling, safe file upload validation,
  SSRF and constant-time HMAC verification, secret scrubbing, and liveness/
  readiness operational probes. Use when hardening settings, securing endpoints,
  handling file uploads, or verifying operational readiness.
---

# Django Security & Production Operations

Security checks belong in consistent, auditable places across settings, API boundaries, and Services—never bolted on ad hoc inside views.

## Core Security Rules

1. **Production Transport & Cookie Hardening (`config/django/production.py`)**:
   - Require explicit `DJANGO_ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` (never `["*"]` in production).
   - Enforce `SECURE_SSL_REDIRECT = True`, `SECURE_HSTS_SECONDS = 31536000` (with subdomains/preload once HTTPS is verified), `SESSION_COOKIE_SECURE = True`, `CSRF_COOKIE_SECURE = True`, `SESSION_COOKIE_HTTPONLY = True`, `X_FRAME_OPTIONS = "DENY"`, and `SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")` when behind a reverse proxy.
2. **Object-Level Authorization (Prevent IDOR)**:
   - Never look up a user-owned resource solely by UUID in a public/authenticated endpoint without checking ownership (`actor`) or staff privileges in the Service/Repository.
   - Prefer scoped Repository queries (`get_for_user(object_id=..., user_id=...)`) or explicit ownership assertions raising `ResourceNotFoundError` / `PermissionDeniedError`.
3. **Throttling & Abuse Protection**:
   - Configure global `AnonRateThrottle` / `UserRateThrottle` defaults and attach stricter `ScopedRateThrottle` scopes (`auth_login`, `auth_register`, `sensitive_write`) to unauthenticated or costly endpoints.
4. **File Upload Safety**:
   - Enforce maximum byte sizes, extension allowlists, and content/magic-byte verification before storing user-uploaded files.
   - Generate unpredictable UUID storage keys (`uuid.uuid4()`); never use raw user filenames as filesystem/S3 paths (prevents Path Traversal and collisions).
   - Serve private user uploads via short-lived presigned S3 URLs or authorized streaming—never expose sensitive files on unauthenticated public paths.
5. **External HTTP, SSRF & Signature Hygiene**:
   - Validate any user-supplied URLs before server-side requests (HTTPS scheme only, resolve DNS and block private/loopback/link-local IP ranges).
   - Verify HMAC signatures using `hmac.compare_digest(...)` in constant time—never `==`.
   - Never log `Authorization` headers, JWTs, API keys, passwords, or raw PII.
6. **Health & Readiness Probes**:
   - Expose unauthenticated `GET /health/` (fast process liveness) and `GET /ready/` (PostgreSQL + Redis verification returning `503` on failure) for orchestrators and load balancers.

## Detailed Reference

- Production settings hardening, DRF `ScopedRateThrottle`, magic-byte upload validator, SSRF guard, and constant-time HMAC helper: [references/security-hardening-checklist.md](./references/security-hardening-checklist.md)

## Verification

```bash
uv run python manage.py check --deploy --settings=config.django.production
uv run ruff check .
uv run pytest
```
