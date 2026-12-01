import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import User
from tests.factories import UserFactory

pytestmark = pytest.mark.django_db

REGISTER_URL = reverse("accounts:register")
TOKEN_URL = reverse("accounts:token")
REFRESH_URL = reverse("accounts:token-refresh")
ME_URL = reverse("accounts:me")
STRONG_PASSWORD = "correct-horse-battery-42"


# Register


def test_register_creates_user(anonymous_client: APIClient) -> None:
    response = anonymous_client.post(
        REGISTER_URL, {"email": "Ann@Example.com", "password": STRONG_PASSWORD}, format="json"
    )

    assert response.status_code == 201
    assert response.json()["email"] == "ann@example.com"
    assert "password" not in response.json()
    assert User.objects.get(email="ann@example.com").check_password(STRONG_PASSWORD)


def test_register_rejects_email_taken_in_other_case(anonymous_client: APIClient) -> None:
    UserFactory.create(email="ann@example.com")

    response = anonymous_client.post(
        REGISTER_URL, {"email": "ANN@example.com", "password": STRONG_PASSWORD}, format="json"
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_error"
    assert "email" in response.json()["error"]["details"]


def test_register_rejects_weak_password(anonymous_client: APIClient) -> None:
    response = anonymous_client.post(
        REGISTER_URL, {"email": "ann@example.com", "password": "12345"}, format="json"
    )

    assert response.status_code == 400
    assert "password" in response.json()["error"]["details"]
    assert not User.objects.exists()


def test_register_rejects_invalid_email(anonymous_client: APIClient) -> None:
    response = anonymous_client.post(
        REGISTER_URL, {"email": "not-an-email", "password": STRONG_PASSWORD}, format="json"
    )

    assert response.status_code == 400
    assert "email" in response.json()["error"]["details"]


# Tokens


def test_token_obtain_accepts_email_in_any_case(anonymous_client: APIClient) -> None:
    UserFactory.create(email="ann@example.com", password=STRONG_PASSWORD)

    response = anonymous_client.post(
        TOKEN_URL, {"email": "Ann@Example.COM", "password": STRONG_PASSWORD}, format="json"
    )

    assert response.status_code == 200
    assert {"access", "refresh"} <= response.json().keys()


def test_token_obtain_with_wrong_password_returns_401(anonymous_client: APIClient) -> None:
    UserFactory.create(email="ann@example.com", password=STRONG_PASSWORD)

    response = anonymous_client.post(
        TOKEN_URL, {"email": "ann@example.com", "password": "wrong-password"}, format="json"
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "authentication_failed"


def test_token_refresh_returns_new_access_token(anonymous_client: APIClient) -> None:
    UserFactory.create(email="ann@example.com", password=STRONG_PASSWORD)
    tokens = anonymous_client.post(
        TOKEN_URL, {"email": "ann@example.com", "password": STRONG_PASSWORD}, format="json"
    ).json()

    response = anonymous_client.post(REFRESH_URL, {"refresh": tokens["refresh"]}, format="json")

    assert response.status_code == 200
    assert "access" in response.json()


# Me


def test_me_returns_current_user(user: User, user_client: APIClient) -> None:
    response = user_client.get(ME_URL)

    assert response.status_code == 200
    assert response.json()["email"] == user.email


def test_me_requires_authentication(anonymous_client: APIClient) -> None:
    response = anonymous_client.get(ME_URL)

    assert response.status_code == 401
    assert response.json() == {
        "error": {
            "code": "not_authenticated",
            "message": "Authentication credentials were not provided.",
            "details": {},
        }
    }


def test_me_rejects_invalid_token(anonymous_client: APIClient) -> None:
    anonymous_client.credentials(HTTP_AUTHORIZATION="Bearer not-a-real-token")

    response = anonymous_client.get(ME_URL)

    assert response.status_code == 401
    assert response.json() == {
        "error": {
            "code": "token_not_valid",
            "message": "Given token not valid for any token type",
            "details": {},
        }
    }


# Docs


def test_openapi_schema_and_docs_are_public(anonymous_client: APIClient) -> None:
    assert anonymous_client.get(reverse("schema")).status_code == 200
    assert anonymous_client.get(reverse("docs")).status_code == 200
