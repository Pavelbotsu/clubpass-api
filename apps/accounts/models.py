from typing import Any, ClassVar

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models


class UserManager(BaseUserManager["User"]):
    use_in_migrations = True

    @classmethod
    def normalize_email(cls, email: str | None) -> str:
        # Treat emails as case-insensitive so "Ann@x.com" and "ann@x.com" are one account.
        # AbstractUser.clean() also calls this, so admin forms get the same normalization.
        return super().normalize_email(email).lower()

    def get_by_natural_key(self, username: str | None) -> "User":
        # Django's login backend looks users up here; normalize so "Ann@x.com" can log in.
        return self.get(email=self.normalize_email(username))

    def create_user(self, email: str, password: str | None = None, **extra_fields: Any) -> "User":
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(
        self, email: str, password: str | None = None, **extra_fields: Any
    ) -> "User":
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if extra_fields["is_staff"] is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields["is_superuser"] is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        return self._create_user(email, password, **extra_fields)

    def _create_user(self, email: str, password: str | None, **extra_fields: Any) -> "User":
        if not email:
            raise ValueError("Users must have an email address.")
        user = self.model(email=self.normalize_email(email), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user


class User(AbstractUser):
    # Log in with email: drop the inherited username column entirely.
    username = None  # type: ignore[assignment]
    email = models.EmailField(unique=True)
    # Created on the first checkout and reused, so one person is one Stripe customer.
    stripe_customer_id = models.CharField(max_length=255, blank=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS: ClassVar[list[str]] = []

    objects: ClassVar[UserManager] = UserManager()  # type: ignore[assignment]

    class Meta:
        ordering = ("email",)
        constraints = (
            models.UniqueConstraint(
                fields=("stripe_customer_id",),
                condition=~models.Q(stripe_customer_id=""),
                name="accounts_user_unique_stripe_customer_id",
            ),
        )

    def __str__(self) -> str:
        return self.email
