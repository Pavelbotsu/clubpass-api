from unittest.mock import MagicMock

import pytest
import stripe
from django.core.exceptions import ValidationError
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.billing.models import MembershipPlan, SubscriptionStatus
from apps.billing.services import start_checkout
from tests.factories import MembershipPlanFactory, SubscriptionFactory, UserFactory

pytestmark = pytest.mark.django_db


def _checkout_url(plan: MembershipPlan) -> str:
    return reverse("billing:plan-checkout", args=[plan.club.slug, plan.pk])


# Service


def test_start_checkout_returns_stripe_url(stripe_mock: MagicMock) -> None:
    user = UserFactory.create()
    plan = MembershipPlanFactory.create()

    url = start_checkout(user=user, plan=plan)

    assert url == "https://checkout.stripe.com/c/pay/cs_test_123"
    stripe_mock.create_checkout_session.assert_called_once_with(
        customer_id="cus_test_123",
        price_id="price_test_123",
        metadata={"user_id": str(user.pk), "plan_id": str(plan.pk)},
    )


def test_start_checkout_saves_customer_and_price_ids(stripe_mock: MagicMock) -> None:
    user = UserFactory.create()
    plan = MembershipPlanFactory.create(name="Standard", price_cents=2500)

    start_checkout(user=user, plan=plan)

    user.refresh_from_db()
    plan.refresh_from_db()
    assert user.stripe_customer_id == "cus_test_123"
    assert plan.stripe_price_id == "price_test_123"
    stripe_mock.create_price.assert_called_once_with(
        product_name=str(plan),
        unit_amount=2500,
        currency="eur",
        interval="month",
        plan_id=plan.pk,
    )


def test_start_checkout_reuses_existing_customer_and_price(stripe_mock: MagicMock) -> None:
    user = UserFactory.create(stripe_customer_id="cus_existing")
    plan = MembershipPlanFactory.create(stripe_price_id="price_existing")

    start_checkout(user=user, plan=plan)

    stripe_mock.create_customer.assert_not_called()
    stripe_mock.create_price.assert_not_called()
    stripe_mock.create_checkout_session.assert_called_once()
    assert stripe_mock.create_checkout_session.call_args.kwargs["customer_id"] == "cus_existing"


def test_start_checkout_for_archived_plan_raises_plan_inactive(stripe_mock: MagicMock) -> None:
    plan = MembershipPlanFactory.create(is_active=False)

    with pytest.raises(ValidationError) as error:
        start_checkout(user=UserFactory.create(), plan=plan)

    assert error.value.code == "plan_inactive"
    stripe_mock.create_checkout_session.assert_not_called()


@pytest.mark.parametrize("status", [SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE])
def test_start_checkout_with_live_subscription_raises_already_subscribed(
    stripe_mock: MagicMock, status: str
) -> None:
    subscription = SubscriptionFactory.create(status=status)
    other_plan = MembershipPlanFactory.create(club=subscription.club)

    with pytest.raises(ValidationError) as error:
        start_checkout(user=subscription.user, plan=other_plan)

    assert error.value.code == "already_subscribed"


def test_start_checkout_after_cancellation_is_allowed(stripe_mock: MagicMock) -> None:
    subscription = SubscriptionFactory.create(status=SubscriptionStatus.CANCELED)

    start_checkout(user=subscription.user, plan=subscription.plan)

    stripe_mock.create_checkout_session.assert_called_once()


# API


def test_checkout_endpoint_returns_201_with_url(
    stripe_mock: MagicMock, user_client: APIClient
) -> None:
    plan = MembershipPlanFactory.create()

    response = user_client.post(_checkout_url(plan))

    assert response.status_code == 201
    assert response.json() == {"checkout_url": "https://checkout.stripe.com/c/pay/cs_test_123"}


def test_checkout_endpoint_reports_business_rule_errors(
    stripe_mock: MagicMock, user_client: APIClient
) -> None:
    plan = MembershipPlanFactory.create(is_active=False)

    response = user_client.post(_checkout_url(plan))

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "plan_inactive"


def test_checkout_endpoint_maps_stripe_failure_to_502(
    stripe_mock: MagicMock, user_client: APIClient
) -> None:
    stripe_mock.create_checkout_session.side_effect = stripe.APIConnectionError("network down")
    plan = MembershipPlanFactory.create()

    response = user_client.post(_checkout_url(plan))

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "payment_provider_error"


def test_checkout_for_plan_of_other_club_returns_404(
    stripe_mock: MagicMock, user: User, user_client: APIClient
) -> None:
    plan = MembershipPlanFactory.create()
    other_plan = MembershipPlanFactory.create()

    response = user_client.post(
        reverse("billing:plan-checkout", args=[plan.club.slug, other_plan.pk])
    )

    assert response.status_code == 404


def test_checkout_requires_auth(stripe_mock: MagicMock, anonymous_client: APIClient) -> None:
    plan = MembershipPlanFactory.create()

    assert anonymous_client.post(_checkout_url(plan)).status_code == 401
    stripe_mock.create_checkout_session.assert_not_called()
