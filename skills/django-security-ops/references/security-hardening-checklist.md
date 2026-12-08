# Security Hardening & Validation Reference

## 1. `config/django/production.py` Hardening Template

```python
from config.django.base import *  # noqa: F403
from config.env import env, env_list

DEBUG = False
ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env.bool("DJANGO_SECURE_SSL_REDIRECT", default=True)
SECURE_HSTS_SECONDS = env.int("DJANGO_SECURE_HSTS_SECONDS", default=31536000)
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True

SESSION_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = True
CSRF_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"

CONN_MAX_AGE = env.int("DJANGO_CONN_MAX_AGE", default=60)
```

---

## 2. Scoped DRF Throttling for Auth & Sensitive Endpoints

In `config/settings/drf.py`:

```python
REST_FRAMEWORK["DEFAULT_THROTTLE_CLASSES"] = (
    "rest_framework.throttling.AnonRateThrottle",
    "rest_framework.throttling.UserRateThrottle",
    "rest_framework.throttling.ScopedRateThrottle",
)
REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"] = {
    "anon": "60/min",
    "user": "300/min",
    "auth_login": "10/min",
    "auth_register": "5/min",
}
```

On the `APIView`:

```python
class AuthLoginApi(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "auth_login"
    ...
```

---

## 3. Safe File Upload Validator (`apps/core/validators.py`)

```python
import uuid
from pathlib import Path

from django.core.files.uploadedfile import UploadedFile

from apps.core.exceptions import ApplicationError

ALLOWED_IMAGE_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".webp": (b"RIFF",),
}


def validate_uploaded_image(
    *,
    file_obj: UploadedFile,
    max_bytes: int = 5 * 1024 * 1024,
) -> str:
    """Validate size, extension, and magic bytes; return a safe UUID filename."""
    if file_obj.size is None or file_obj.size <= 0 or file_obj.size > max_bytes:
        raise ApplicationError(message="Uploaded file size is outside allowed limits.")

    ext = Path(file_obj.name or "").suffix.lower()
    expected_prefixes = ALLOWED_IMAGE_SIGNATURES.get(ext)
    if not expected_prefixes:
        raise ApplicationError(message="Unsupported file extension.")

    pos = file_obj.tell()
    header = file_obj.read(16)
    file_obj.seek(pos)
    if not any(header.startswith(prefix) for prefix in expected_prefixes):
        raise ApplicationError(message="File content does not match declared file type.")

    return f"{uuid.uuid4()}{ext}"
```

---

## 4. Constant-Time HMAC & Basic SSRF Guard

```python
import hashlib
import hmac
import ipaddress
import socket
from urllib.parse import urlparse


def verify_hmac_sha256(*, payload: bytes, secret: str, signature_hex: str) -> bool:
    """Compare HMAC-SHA256 digests in constant time to prevent timing attacks."""
    expected = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_hex.strip().lower())


def is_safe_public_https_url(*, raw_url: str) -> bool:
    """Reject non-HTTPS URLs or hostnames resolving to private/loopback/link-local IPs."""
    parsed = urlparse(raw_url)
    if parsed.scheme != "https" or not parsed.hostname:
        return False

    try:
        addr_infos = socket.getaddrinfo(parsed.hostname, None)
    except socket.gaierror:
        return False

    for info in addr_infos:
        ip_obj = ipaddress.ip_address(info[4][0])
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
        ):
            return False
    return True
```
