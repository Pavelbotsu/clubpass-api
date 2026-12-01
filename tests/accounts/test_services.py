import pytest
from django.core.exceptions import ValidationError

from apps.accounts.models import User
from apps.accounts.services import register_user
from tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def test_register_user_creates_user_with_hashed_password() -> None:
    user = register_user(email="Ann@Example.com", password="correct-horse-battery-42")

    assert user.email == "ann@example.com"
    assert user.password != "correct-horse-battery-42"
    assert user.check_password("correct-horse-battery-42")


def test_register_user_with_taken_email_raises_email_taken() -> None:
    # Simulates the race the serializer check cannot prevent: the row appears in between.
    UserFactory.create(email="ann@example.com")

    with pytest.raises(ValidationError) as error:
        register_user(email="ann@example.com", password="correct-horse-battery-42")

    assert error.value.code == "email_taken"
    assert User.objects.count() == 1


def test_get_by_natural_key_ignores_email_case() -> None:
    user = UserFactory.create(email="ann@example.com")

    assert User.objects.get_by_natural_key("ANN@Example.com") == user
