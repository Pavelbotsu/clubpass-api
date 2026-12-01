import pytest
from django.db import IntegrityError

from apps.accounts.models import User
from tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def test_create_user_with_email() -> None:
    user = User.objects.create_user(email="ann@example.com", password="s3cret-pass")

    assert user.email == "ann@example.com"
    assert user.check_password("s3cret-pass")
    assert user.is_active
    assert not user.is_staff
    assert not user.is_superuser


def test_create_user_lowercases_email() -> None:
    user = User.objects.create_user(email="Ann.Smith@Example.COM")

    assert user.email == "ann.smith@example.com"


def test_create_user_without_email_raises() -> None:
    with pytest.raises(ValueError, match="email"):
        User.objects.create_user(email="")


def test_create_user_rejects_email_differing_only_in_case() -> None:
    UserFactory.create(email="ann@example.com")

    with pytest.raises(IntegrityError):
        User.objects.create_user(email="ANN@example.com")


def test_full_clean_lowercases_email() -> None:
    user = User(email="Ann@Example.com")
    user.set_unusable_password()

    user.full_clean()

    assert user.email == "ann@example.com"


def test_create_superuser_sets_staff_and_superuser() -> None:
    user = User.objects.create_superuser(email="admin@example.com", password="s3cret-pass")

    assert user.is_staff
    assert user.is_superuser


def test_create_superuser_with_is_staff_false_raises() -> None:
    with pytest.raises(ValueError, match="is_staff"):
        User.objects.create_superuser(email="admin@example.com", is_staff=False)


def test_create_superuser_with_is_superuser_false_raises() -> None:
    with pytest.raises(ValueError, match="is_superuser"):
        User.objects.create_superuser(email="admin@example.com", is_superuser=False)


def test_user_str_returns_email() -> None:
    user = UserFactory.create(email="ann@example.com")

    assert str(user) == "ann@example.com"
