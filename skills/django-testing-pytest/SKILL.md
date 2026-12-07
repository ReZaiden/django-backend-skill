---
name: django-testing-pytest
description: >-
  Write pure pytest and pytest-django test suites mirroring app layers, using
  factory_boy + faker, conftest.py fixtures, monkeypatch for external I/O and
  Celery mocks, django_assert_num_queries N+1 guards, and on_commit tests.
  Use when writing tests, test fixtures, or factories for Django backends.
---

# Django Testing with `pytest-django` & `factory_boy`

Test every layer systematically using fast, isolated `pytest` functions—never `unittest.TestCase` or DRF's `APITestCase`.

## Core Testing Rules

1. **Pure `pytest` Functions Only**:
   - Mark database tests with `@pytest.mark.django_db`.
   - Use `pytest.raises(...)`, plain `assert`, and `pytest.mark.parametrize` for edge cases.
   - Skip `@pytest.mark.django_db` for pure unit tests (e.g., `model.clean()` validation without DB writes, pure helper functions).
2. **Mirror Source Layers (`apps/<domain>/tests/`)**:
   - `conftest.py`: app-scoped fixtures and `autouse=True` external I/O / Celery `.delay()` stubs.
   - `factories.py`: `factory_boy.django.DjangoModelFactory` classes using `faker` (`factory.Faker`).
   - `test_models.py`: `clean()` / `full_clean()`, `Meta.constraints` (`ValidationError` / `IntegrityError`), properties.
   - `test_repositories.py`: custom queries, filters, annotations, `select_for_update`, query counts.
   - `test_services.py`: business rules, DI unit tests (faking repositories/clients), atomic rollback, `on_commit` dispatch assertions.
   - `test_api.py`: auth (`401`/`403`), input validation (`400` normalized schema), success contracts, pagination, `django_assert_num_queries`.
   - `test_admin.py`: admin registration, `get_queryset`, custom `@admin.action` delegation.
   - `test_tasks.py`: task registration, execution under success/timeout/permanent-error/retry, and `on_failure` callbacks.
3. **Never Hit Real External Networks**:
   Stub all `integrations/` HTTP clients and `.delay()` calls in `conftest.py` using `monkeypatch` or `unittest.mock.MagicMock`. Test HTTP client parsing separately using `httpx.MockTransport`.
4. **Verify Query Counts & Transactions**:
   - Use `django_assert_num_queries` on list/detail endpoints and repository methods to prevent N+1 regressions.
   - Test `transaction.on_commit(...)` hooks using `django_capture_on_commit_callbacks(execute=True)` or `@pytest.mark.django_db(transaction=True)`.

## Detailed Reference

- Root `conftest.py`, `factory_boy` factories, N+1 assertions, `on_commit` testing, `httpx.MockTransport`, and Celery task test templates: [references/pytest-factories-examples.md](./references/pytest-factories-examples.md)

## Verification

```bash
uv run ruff check apps/<domain>/tests
uv run pytest apps/<domain> --cov=apps.<domain> --cov-report=term-missing
```
