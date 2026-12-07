# Database Constraints & Model Validation

## 1. Enforcing Invariants with Django 5+ `Meta.constraints`

Prefer database constraints over application-only checks whenever the rule involves local columns or uniqueness. Notice Django 5.1+ uses `condition=` (replacing the deprecated `check=` kwarg).

```python
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q

from apps.core.models import BaseModel


class Campaign(BaseModel):
    """Example model demonstrating constraints, indexes, and local clean()."""

    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, unique=True)
    status = models.CharField(max_length=20, default="draft", db_index=True)
    start_date = models.DateField()
    end_date = models.DateField()
    discount_percent = models.PositiveSmallIntegerField(default=0)
    is_featured = models.BooleanField(default=False)

    class Meta:
        indexes = [
            models.Index(fields=["status", "-created_at"], name="idx_campaign_status_created"),
            models.Index(
                fields=["start_date"],
                condition=Q(is_featured=True),
                name="idx_campaign_featured_start",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(start_date__lt=F("end_date")),
                name="chk_campaign_start_before_end",
            ),
            models.CheckConstraint(
                condition=Q(discount_percent__lte=100),
                name="chk_campaign_discount_pct_0_100",
            ),
            models.UniqueConstraint(
                fields=["name"],
                condition=Q(status="active"),
                name="uq_campaign_active_name",
            ),
        ]

    def clean(self) -> None:
        if self.start_date and self.end_date and self.start_date >= self.end_date:
            raise ValidationError({"end_date": "End date must be after start date."})

    @property
    def is_single_day(self) -> bool:
        return self.start_date == self.end_date
```

## 2. When to Validate in `clean()` vs `Service`

| Put validation in `Model.clean()` when... | Move validation to `Service` when... |
| :--- | :--- |
| Validating combinations of local, **non-relational** fields on one instance | Validation spans relations, aggregates, or additional queries |
| Rule should apply uniformly in Services, Django Admin forms, and CLI tools | Rule depends on current actor permissions, quotas, or external state |
| Check is fast and side-effect free | Validation involves locks (`select_for_update`) or multi-entity invariants |

## 3. Calling `full_clean()` Before `save()`

- `BaseRepository.create()`, `BaseRepository.save()`, and `model_update()` automatically call `instance.full_clean()` before saving.
- Calling `full_clean()` catches both `clean()` errors and `Meta.constraints` violations as `django.core.exceptions.ValidationError` (which `custom_exception_handler` translates cleanly into a `400` JSON response) instead of leaking raw database `IntegrityError` exceptions.
- Warning: `QuerySet.bulk_create()` and `QuerySet.update()` bypass `full_clean()` and `save()`—only use them when inputs are already validated in the Service layer.

## 4. Model `@property` & Helper Method Boundaries

- **Safe `@property`**: Derived purely from fields already loaded on `self` (e.g., `has_started`, `full_name`).
- **Forbidden `@property`**: Accessing `self.items.count()`, `self.profile.tier`, or performing ORM queries inside a `@property` used during list serialization (triggers N+1 queries). Move relational calculations to Repository annotations (`annotate(...)`, `Exists(...)`).
