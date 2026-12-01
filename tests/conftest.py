import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from tests.factories import UserFactory
from tests.helpers import api_client_for


@pytest.fixture
def anonymous_client() -> APIClient:
    return APIClient()


@pytest.fixture
def user() -> User:
    return UserFactory.create()


@pytest.fixture
def user_client(user: User) -> APIClient:
    return api_client_for(user)
