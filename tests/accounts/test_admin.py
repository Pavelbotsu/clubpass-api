import pytest
from django.test import Client
from django.urls import reverse

from apps.accounts.models import User

pytestmark = pytest.mark.django_db


def test_admin_add_user_form_creates_user_with_lowercased_email(admin_client: Client) -> None:
    response = admin_client.post(
        reverse("admin:accounts_user_add"),
        {
            "email": "New.Member@Example.com",
            "usable_password": "true",
            "password1": "a-Strong-pass-123",
            "password2": "a-Strong-pass-123",
        },
    )

    assert response.status_code == 302
    assert User.objects.filter(email="new.member@example.com").exists()


def test_admin_user_changelist_loads(admin_client: Client) -> None:
    response = admin_client.get(reverse("admin:accounts_user_changelist"))

    assert response.status_code == 200
