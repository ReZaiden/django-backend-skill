# Custom User & JWT Foundation (`apps/users`)

Use an email-based custom user model from initial migration (`AUTH_USER_MODEL = "users.User"`) and stateless JWT authentication via `djangorestframework-simplejwt`.

## App Structure

```text
apps/users/
├── __init__.py
├── apps.py
├── constants.py
├── exceptions.py                 # InvalidCredentialsError, EmailAlreadyExistsError, UserNotFoundError
├── models/
│   ├── __init__.py
│   └── user.py                   # User + UserManager
├── repositories/
│   ├── __init__.py
│   └── users.py                  # UserRepository(BaseRepository[User])
├── services/
│   ├── __init__.py
│   └── auth.py                   # AuthService (register, authenticate, build_tokens)
├── api/
│   ├── __init__.py
│   ├── serializers.py            # UserRegisterInputSerializer, AuthLoginInputSerializer, AuthTokenResponseSerializer, UserOutputSerializer
│   ├── urls.py
│   └── views.py                  # AuthRegisterApi, AuthLoginApi, AuthRefreshApi, UserMeApi
└── tests/
    ├── __init__.py
    ├── conftest.py
    ├── factories.py
    ├── test_models.py
    ├── test_repositories.py
    ├── test_services.py
    └── test_api.py
```

## `apps/users/models/user.py`

```python
from typing import Any, ClassVar

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models

from apps.core.models import BaseModel


class UserManager(BaseUserManager["User"]):
    """Custom manager using normalized lowercase email as the unique identifier."""

    def create_user(
        self,
        email: str,
        password: str | None = None,
        **extra_fields: Any,  # noqa: ANN401
    ) -> "User":
        if not email:
            raise ValueError("The email field must be set.")
        normalized_email = self.normalize_email(email).lower()
        user = self.model(email=normalized_email, **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.full_clean()
        user.save(using=self._db)
        return user

    def create_superuser(
        self,
        email: str,
        password: str,
        **extra_fields: Any,  # noqa: ANN401
    ) -> "User":
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")

        return self.create_user(email=email, password=password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin, BaseModel):
    """Email-authenticated custom user model."""

    email = models.EmailField(unique=True, max_length=255)
    full_name = models.CharField(max_length=150, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)

    objects: ClassVar[UserManager] = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS: ClassVar[list[str]] = []

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.email
```

## `apps/users/repositories/users.py`

```python
from apps.core.repositories.base import BaseRepository
from apps.users.models import User


class UserRepository(BaseRepository[User]):
    """Repository encapsulating User database queries."""

    model = User

    def get_by_email(self, *, email: str) -> User | None:
        return self.get_queryset().filter(email=email.strip().lower()).first()

    def email_exists(self, *, email: str) -> bool:
        return self.get_queryset().filter(email=email.strip().lower()).exists()
```

## `apps/users/services/auth.py`

```python
from dataclasses import dataclass

from django.contrib.auth import authenticate
from django.db import transaction
from rest_framework_simplejwt.tokens import RefreshToken

from apps.users.exceptions import EmailAlreadyExistsError, InvalidCredentialsError
from apps.users.models import User
from apps.users.repositories import UserRepository


@dataclass(frozen=True)
class AuthTokens:
    access: str
    refresh: str
    user: User


class AuthService:
    """Handles user registration and JWT credential authentication."""

    def __init__(self, user_repo: UserRepository | None = None) -> None:
        self.user_repo = user_repo or UserRepository()

    @transaction.atomic
    def register(self, *, email: str, password: str, full_name: str = "") -> AuthTokens:
        normalized_email = email.strip().lower()
        if self.user_repo.email_exists(email=normalized_email):
            raise EmailAlreadyExistsError()

        user = User.objects.create_user(
            email=normalized_email,
            password=password,
            full_name=full_name.strip(),
        )
        return self.issue_tokens(user=user)

    def login(self, *, email: str, password: str) -> AuthTokens:
        normalized_email = email.strip().lower()
        user = authenticate(email=normalized_email, password=password)
        if not isinstance(user, User) or not user.is_active:
            raise InvalidCredentialsError()
        return self.issue_tokens(user=user)

    def issue_tokens(self, *, user: User) -> AuthTokens:
        refresh = RefreshToken.for_user(user)
        return AuthTokens(
            access=str(refresh.access_token),
            refresh=str(refresh),
            user=user,
        )
```

## API Boundary (`apps/users/api/views.py`)

- `AuthRegisterApi` (`AllowAny`, scoped throttle): validates `UserRegisterInputSerializer`, calls `self.auth_service.register(...)`, returns `201` serialized with `AuthTokenResponseSerializer`.
- `AuthLoginApi` (`AllowAny`, scoped throttle): validates `AuthLoginInputSerializer`, calls `self.auth_service.login(...)`, returns `200` serialized with `AuthTokenResponseSerializer`.
- `AuthRefreshApi`: subclasses or wraps `TokenRefreshView` with `@extend_schema(tags=["Auth"])`.
- `UserMeApi` (`IsAuthenticated`): returns `UserOutputSerializer(request.user).data`.
- **Admin note (`apps/users/admin/user.py`)**: Subclass `BaseUserAdmin` directly (`class UserAdmin(BaseUserAdmin):`)—never subscript `BaseUserAdmin[User]`, which raises `TypeError` at runtime in Python/Django 5.2 and fails Pyright with `AbstractBaseUser`.
