import pytest
from django.test import Client
from django.urls import reverse

from tests.factories import ResultFactory
from tests.helpers import count_queries

pytestmark = pytest.mark.django_db

ALL_MODELS = ["event", "registration", "result"]


@pytest.mark.parametrize("model_name", ALL_MODELS)
def test_changelist_loads(admin_client: Client, model_name: str) -> None:
    # A result also creates its registration, event, club and user.
    ResultFactory.create()

    response = admin_client.get(reverse(f"admin:events_{model_name}_changelist"))

    assert response.status_code == 200


@pytest.mark.parametrize("model_name", ALL_MODELS)
def test_changelist_query_count_does_not_grow_with_rows(
    admin_client: Client, model_name: str
) -> None:
    url = reverse(f"admin:events_{model_name}_changelist")
    ResultFactory.create()
    count_queries(admin_client, url)  # warm-up: first request fills per-process caches
    queries_with_one_row = count_queries(admin_client, url)

    ResultFactory.create_batch(3)

    assert count_queries(admin_client, url) == queries_with_one_row
