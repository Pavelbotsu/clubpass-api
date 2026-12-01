import pytest
from django.test import Client
from django.urls import reverse

from tests.factories import MembershipPlanFactory, PaymentFactory, StripeEventFactory
from tests.helpers import count_queries

pytestmark = pytest.mark.django_db

ALL_MODELS = ["membershipplan", "subscription", "payment", "stripeevent"]
STRIPE_MODELS = ["subscription", "payment", "stripeevent"]


def _create_billing_rows(count: int) -> None:
    # Each payment also creates its subscription, plan, club and user.
    PaymentFactory.create_batch(count)
    StripeEventFactory.create_batch(count)


@pytest.mark.parametrize("model_name", ALL_MODELS)
def test_changelist_loads(admin_client: Client, model_name: str) -> None:
    _create_billing_rows(1)

    response = admin_client.get(reverse(f"admin:billing_{model_name}_changelist"))

    assert response.status_code == 200


@pytest.mark.parametrize("model_name", ALL_MODELS)
def test_changelist_query_count_does_not_grow_with_rows(
    admin_client: Client, model_name: str
) -> None:
    url = reverse(f"admin:billing_{model_name}_changelist")
    _create_billing_rows(1)
    count_queries(admin_client, url)  # warm-up: first request fills per-process caches
    queries_with_one_row = count_queries(admin_client, url)

    _create_billing_rows(3)

    assert count_queries(admin_client, url) == queries_with_one_row


@pytest.mark.parametrize("model_name", STRIPE_MODELS)
def test_stripe_models_cannot_be_added(admin_client: Client, model_name: str) -> None:
    response = admin_client.get(reverse(f"admin:billing_{model_name}_add"))

    assert response.status_code == 403


@pytest.mark.parametrize("model_name", STRIPE_MODELS)
def test_stripe_models_cannot_be_changed_or_deleted(admin_client: Client, model_name: str) -> None:
    payment = PaymentFactory.create()
    event = StripeEventFactory.create()
    object_ids = {
        "subscription": payment.subscription.pk,
        "payment": payment.pk,
        "stripeevent": event.pk,
    }
    object_id = object_ids[model_name]

    change_response = admin_client.post(
        reverse(f"admin:billing_{model_name}_change", args=[object_id]), {}
    )
    delete_response = admin_client.post(
        reverse(f"admin:billing_{model_name}_delete", args=[object_id]), {"post": "yes"}
    )

    assert change_response.status_code == 403
    assert delete_response.status_code == 403


def test_archive_and_activate_plan_actions(admin_client: Client) -> None:
    plan = MembershipPlanFactory.create(is_active=True)
    url = reverse("admin:billing_membershipplan_changelist")

    admin_client.post(url, {"action": "archive_plans", "_selected_action": [plan.pk]})
    plan.refresh_from_db()
    assert plan.is_active is False

    admin_client.post(url, {"action": "activate_plans", "_selected_action": [plan.pk]})
    plan.refresh_from_db()
    assert plan.is_active is True
