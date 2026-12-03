from typing import Any

import pytest
from django.conf import settings
from django.urls import reverse
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


@pytest.fixture
def operations(anonymous_client: APIClient) -> dict[tuple[str, str], dict[str, Any]]:
    schema = anonymous_client.get(reverse("schema"), {"format": "json"}).json()
    return {
        (path, method): operation
        for path, methods in schema["paths"].items()
        for method, operation in methods.items()
    }


@pytest.mark.parametrize(
    ("path", "method", "tag"),
    [
        ("/api/v1/auth/token/", "post", "accounts"),
        ("/api/v1/clubs/{club_slug}/members/", "get", "clubs"),
        ("/api/v1/clubs/{club_slug}/plans/", "get", "billing"),
        ("/api/v1/clubs/{club_slug}/events/", "get", "events"),
    ],
)
def test_endpoints_are_grouped_by_the_app_that_owns_them(
    operations: dict[tuple[str, str], dict[str, Any]], path: str, method: str, tag: str
) -> None:
    assert operations[(path, method)]["tags"] == [tag]


def test_every_endpoint_has_a_documented_group(
    operations: dict[tuple[str, str], dict[str, Any]],
) -> None:
    documented = {tag["name"] for tag in settings.SPECTACULAR_SETTINGS["TAGS"]}
    used = {tag for operation in operations.values() for tag in operation["tags"]}

    assert used == documented


def test_stripe_webhook_is_not_in_the_public_docs(
    operations: dict[tuple[str, str], dict[str, Any]],
) -> None:
    assert not any(path.startswith("/api/v1/billing/webhooks/") for path, _ in operations)
