from collections.abc import Iterator
from unittest.mock import patch

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from tests.factories import UserFactory
from tests.helpers import api_client_for


@pytest.fixture(autouse=True)
def _block_real_stripe_calls() -> Iterator[None]:
    """The suite never talks to Stripe: an unmocked call fails instead of using the network."""

    def fail() -> None:
        raise RuntimeError("Stripe must be mocked in tests (use the stripe_mock fixture).")

    with patch("apps.billing.stripe_gateway._client", side_effect=fail):
        yield


@pytest.fixture
def anonymous_client() -> APIClient:
    return APIClient()


@pytest.fixture
def user() -> User:
    return UserFactory.create()


@pytest.fixture
def user_client(user: User) -> APIClient:
    return api_client_for(user)
