# Modular Config & Settings Layout

Follow the HackSoftware convention: keep `config/django/base.py` clean by splitting third-party integrations into `config/settings/*.py` and environment overrides into `config/django/{local,production,test}.py`.

## `config/env.py`

```python
import os
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent
env = environ.Env()

ENV_FILE = os.getenv("ENV_FILE", str(BASE_DIR / ".envs/.local/.env"))
if os.path.isfile(ENV_FILE):
    env.read_env(ENV_FILE)
```

## `config/django/base.py` (Core Structure)

Include only core Django settings (`SECRET_KEY`, `INSTALLED_APPS`, `MIDDLEWARE`, `TEMPLATES`, `DATABASES`, `AUTH_USER_MODEL = "users.User"`, `TIME_ZONE`, `USE_TZ = True`), then import all `config/settings/*.py` modules at the bottom:

```python
from config.env import BASE_DIR, env

SECRET_KEY = env.str("DJANGO_SECRET_KEY")
DEBUG = env.bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=[])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third-party
    "rest_framework",
    "django_filters",
    "corsheaders",
    "drf_spectacular",
    "django_celery_beat",
    # Local apps
    "apps.core",
    "apps.users",
]

AUTH_USER_MODEL = "users.User"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

# Modular third-party & infrastructure settings
from config.settings.cache import *  # noqa: E402, F403
from config.settings.celery import *  # noqa: E402, F403
from config.settings.cors import *  # noqa: E402, F403
from config.settings.drf import *  # noqa: E402, F403
from config.settings.email import *  # noqa: E402, F403
from config.settings.logging import *  # noqa: E402, F403
from config.settings.storage import *  # noqa: E402, F403
```

## Environment Overrides

- **`config/django/local.py`**: Imports `*` from `base`, sets `DEBUG = True`, `ALLOWED_HOSTS = ["*"]`, enables `django-debug-toolbar` if installed, and uses console email backend by default.
- **`config/django/production.py`**: Imports `*` from `base`, enforces `DEBUG = False`, `SECURE_SSL_REDIRECT`, `SECURE_HSTS_SECONDS`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SECURE_PROXY_SSL_HEADER`, `CONN_MAX_AGE`, and optional Sentry initialization.
- **`config/django/test.py`**: Imports `*` from `base`, sets `PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]`, uses `LocMemCache` (unless a test targets Redis explicitly), and sets `CELERY_TASK_ALWAYS_EAGER = True` / `CELERY_TASK_EAGER_PROPAGATES = True`.

## Key `config/settings/*.py` Modules

### `config/settings/drf.py`

```python
from datetime import timedelta

from config.env import env

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_VERSIONING_CLASS": "rest_framework.versioning.URLPathVersioning",
    "DEFAULT_VERSION": "v1",
    "ALLOWED_VERSIONS": ["v1"],
    "EXCEPTION_HANDLER": "apps.core.exceptions.custom_exception_handler",
    "DEFAULT_THROTTLE_RATES": {
        "anon": env.str("DRF_THROTTLE_ANON", default="60/min"),
        "user": env.str("DRF_THROTTLE_USER", default="300/min"),
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(
        minutes=env.int("JWT_ACCESS_MINUTES", default=30),
    ),
    "REFRESH_TOKEN_LIFETIME": timedelta(
        days=env.int("JWT_REFRESH_DAYS", default=7),
    ),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": False,
}

SPECTACULAR_SETTINGS = {
    "TITLE": env.str("API_TITLE", default="Backend API"),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
}
```

### `config/settings/storage.py` (Django 5 `STORAGES` + Feature Flag)

```python
from config.env import BASE_DIR, env

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

USE_S3_STORAGE = env.bool("USE_S3_STORAGE", default=False)

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

if USE_S3_STORAGE:
    AWS_ACCESS_KEY_ID = env.str("S3_ACCESS_KEY")
    AWS_SECRET_ACCESS_KEY = env.str("S3_SECRET_KEY")
    AWS_STORAGE_BUCKET_NAME = env.str("S3_BUCKET_NAME")
    AWS_S3_ENDPOINT_URL = env.str("S3_ENDPOINT_URL", default="")
    AWS_S3_REGION_NAME = env.str("S3_REGION_NAME", default="us-east-1")
    AWS_DEFAULT_ACL = None
    AWS_QUERYSTRING_AUTH = True
    STORAGES = {
        "default": {"BACKEND": "storages.backends.s3.S3Storage"},
        "staticfiles": {
            "BACKEND": "storages.backends.s3.S3Storage",
            "OPTIONS": {"location": "static"},
        },
    }
```

### `config/settings/cache.py` & `config/settings/celery.py`

- **`cache.py`**: Configure `django.core.cache.backends.redis.RedisCache` from `REDIS_URL` with safe `KEY_PREFIX`.
- **`celery.py`**: Set `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `CELERY_ACCEPT_CONTENT = ["json"]`, `CELERY_TASK_SERIALIZER = "json"`, `CELERY_RESULT_SERIALIZER = "json"`, `CELERY_TASK_ACKS_LATE = True`, `CELERY_TASK_REJECT_ON_WORKER_LOST = True`, `CELERY_WORKER_PREFETCH_MULTIPLIER = 1`, `CELERY_WORKER_MAX_TASKS_PER_CHILD = 50`, `CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"`, and explicit `CELERY_TASK_ROUTES` / queues.

## `config/celery.py` & `config/__init__.py`

```python
# config/celery.py
import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.django.local")

app = Celery("config")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
```

```python
# config/__init__.py
from config.celery import app as celery_app

__all__ = ("celery_app",)
```

## `config/urls.py`

Mount `/health/`, `/ready/`, Django Admin, `drf-spectacular` schema/UI (guarded by staff permission or `DEBUG` in production), and versioned domain routes (`api/<str:version>/<app>/`).
