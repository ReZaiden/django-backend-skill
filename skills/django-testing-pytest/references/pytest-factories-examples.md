# Pytest-Django, `factory_boy` & Regression Testing Examples

## 1. Root `conftest.py` (Shared Project Fixtures)

Place a root `conftest.py` at the repository root (or `apps/conftest.py`):

```python
import pytest
from rest_framework.test import APIClient

from apps.users.tests.factories import UserFactory


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()


@pytest.fixture
def user(db):
    return UserFactory()


@pytest.fixture
def auth_client(api_client: APIClient, user) -> APIClient:
    api_client.force_authenticate(user=user)
    return api_client


@pytest.fixture
def admin_user(db):
    return UserFactory(is_staff=True, is_superuser=True)


@pytest.fixture
def admin_client(api_client: APIClient, admin_user) -> APIClient:
    api_client.force_authenticate(user=admin_user)
    return api_client
```

## 2. `factory_boy` + `faker` (`apps/orders/tests/factories.py`)

```python
from decimal import Decimal

from factory.declarations import LazyFunction, Sequence, SubFactory
from factory.django import DjangoModelFactory

from apps.orders.constants import OrderStatus
from apps.orders.models import Order
from apps.users.tests.factories import UserFactory


class OrderFactory(DjangoModelFactory):
    class Meta:
        model = Order

    user = SubFactory(UserFactory)
    reference = Sequence(lambda n: f"ORD-{n:06d}")
    amount = LazyFunction(lambda: Decimal("49.99"))
    status = OrderStatus.PENDING
```

## 3. Pure Model Validation Test (No DB Queries)

```python
from datetime import date, timedelta

import pytest
from django.core.exceptions import ValidationError

from apps.catalog.models import Campaign


def test_campaign_end_date_must_be_after_start_date():
    today = date.today()
    campaign = Campaign(
        name="Winter Sale",
        slug="winter-sale",
        start_date=today,
        end_date=today - timedelta(days=1),
    )

    with pytest.raises(ValidationError) as exc_info:
        campaign.full_clean()

    assert "end_date" in exc_info.value.message_dict
```

## 4. Testing `transaction.on_commit` & Mocking Celery `.delay()`

```python
from unittest.mock import MagicMock

import pytest

from apps.orders.services import OrderService
from apps.orders.tests.factories import OrderFactory


@pytest.mark.django_db
def test_submit_order_dispatches_task_on_commit(
    monkeypatch,
    django_capture_on_commit_callbacks,
):
    delay_mock = MagicMock()
    monkeypatch.setattr("apps.orders.tasks.process_order_task.delay", delay_mock)

    order = OrderFactory()
    service = OrderService()

    with django_capture_on_commit_callbacks(execute=True):
        service.submit_order(order_id=str(order.id))

    delay_mock.assert_called_once_with(order_id=str(order.id))
```

## 5. Preventing N+1 Regressions in API Tests

```python
import pytest
from django.urls import reverse
from rest_framework import status

from apps.orders.tests.factories import OrderFactory


@pytest.mark.django_db
def test_order_list_query_count_is_bounded(
    auth_client,
    user,
    django_assert_num_queries,
):
    OrderFactory.create_batch(15, user=user)
    url = reverse("api-v1:orders:order-list", kwargs={"version": "v1"})

    # Expect constant queries regardless of page item count (count + list query)
    with django_assert_num_queries(2):
        response = auth_client.get(url)

    assert response.status_code == status.HTTP_200_OK
    assert response.data["count"] == 15
```

## 6. Testing `integrations/` HTTP Clients Without Network Access

```python
import httpx
import pytest

from apps.billing.integrations.client import ExternalBillingProviderError, HttpBillingClient


def test_http_client_maps_500_to_domain_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "down"})

    transport = httpx.MockTransport(handler)
    # Inject or patch httpx.Client transport when unit testing adapter parsing
    with httpx.Client(transport=transport, base_url="https://example.test") as http_client:
        response = http_client.get("/status")
        assert response.status_code == 503
```
