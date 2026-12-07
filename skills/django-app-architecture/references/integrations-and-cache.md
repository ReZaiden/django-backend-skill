# General Caching & External Integrations

## 1. Redis Caching with `CacheService`

Access Django's cache through an injectable `CacheService` rather than calling `django.core.cache.cache` directly inside business logic.

### `apps/core/services/cache.py`

```python
from collections.abc import Callable, Iterable
from typing import Any

from django.core.cache import cache


class CacheService:
    """Injectable wrapper around Django's cache backend."""

    def get(self, *, key: str, default: Any = None) -> Any:  # noqa: ANN401
        return cache.get(key, default)

    def set(self, *, key: str, value: Any, timeout: int | None = None) -> None:  # noqa: ANN401
        cache.set(key, value, timeout=timeout)

    def delete(self, *, key: str) -> None:
        cache.delete(key)

    def delete_many(self, *, keys: Iterable[str]) -> None:
        cache.delete_many(list(keys))

    def get_or_set(
        self,
        *,
        key: str,
        default_fn: Callable[[], Any],
        timeout: int | None = None,
    ) -> Any:  # noqa: ANN401
        return cache.get_or_set(key, default_fn, timeout=timeout)
```

### Caching Rules

- Define TTL constants in `apps/<domain>/constants.py` (e.g., `CACHE_TTL_ITEM_DETAIL: Final[int] = 300`).
- Namespace keys predictably (`<app>:<entity>:<identifier>` or versioned prefixes like `catalog:v1:summary`).
- Pair TTLs with `transaction.on_commit(...)` invalidation on writes or `post_save`/`post_delete` signals with `dispatch_uid`.
- Never cache ORM `Model` instances with lazy relations across requests—cache plain primitives, dicts, or serialized payloads.

---

## 2. General External HTTP Client (`integrations/`)

Whenever an app communicates with an external HTTP service, isolate transport details inside `apps/<domain>/integrations/` behind a `Protocol` or `ABC` and frozen `@dataclass` DTOs.

### `apps/<domain>/integrations/base.py`

```python
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ExchangeRateQuote:
    base_currency: str
    quote_currency: str
    rate: str


class CurrencyClientProtocol(Protocol):
    """Contract for fetching external currency exchange quotes."""

    def fetch_rate(self, *, base: str, quote: str) -> ExchangeRateQuote: ...
```

### `apps/<domain>/integrations/exchange_api.py`

```python
import httpx

from apps.core.exceptions import ApplicationError
from apps.domain_app.integrations.base import ExchangeRateQuote


class ExternalProviderUnavailableError(ApplicationError):
    """Raised when an upstream HTTP integration fails or times out."""

    def __init__(self, message: str = "External service is temporarily unavailable.") -> None:
        super().__init__(message=message, status_code=503)


class HttpExchangeClient:
    """HTTPX client enforcing explicit timeouts and clean DTO mapping."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        timeout_seconds: float = 5.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = httpx.Timeout(timeout_seconds, connect=2.0)

    def fetch_rate(self, *, base: str, quote: str) -> ExchangeRateQuote:
        try:
            with httpx.Client(base_url=self.base_url, timeout=self.timeout) as client:
                response = client.get(
                    "/rates",
                    params={"base": base, "quote": quote},
                    headers={"Authorization": f"Bearer {self.api_key}"},
                )
                response.raise_for_status()
                payload = response.json()
        except httpx.HTTPError as exc:
            raise ExternalProviderUnavailableError() from exc

        return ExchangeRateQuote(
            base_currency=str(payload["base"]),
            quote_currency=str(payload["quote"]),
            rate=str(payload["rate"]),
        )
```

### Integration Guidelines

- **Always set explicit `httpx.Timeout`**—never leave network requests unbounded.
- **Inject the client into the Service** via `__init__(self, client: CurrencyClientProtocol | None = None)` so unit tests pass lightweight fakes without network I/O.
- **Map `httpx.HTTPError` cleanly** to domain `ApplicationError` subclasses (or retryable task exceptions) rather than leaking raw third-party tracebacks to API callers.
- **Never invoke external HTTP clients inside `transaction.atomic()`** blocks unless strictly required—holding database row locks across slow network calls exhausts connection pools.
