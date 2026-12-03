import json
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock, patch

import pytest
import stripe
from django.core import mail
from django.urls import reverse
from rest_framework.test import APIClient

from apps.billing.models import (
    MembershipPlan,
    Payment,
    PaymentStatus,
    StripeEvent,
    Subscription,
    SubscriptionStatus,
)
from apps.clubs.models import ClubMembership, MembershipRole
from apps.clubs.selectors import get_role
from tests.factories import (
    ClubMembershipFactory,
    MembershipPlanFactory,
    PaymentFactory,
    SubscriptionFactory,
    UserFactory,
)
from tests.helpers import stripe_signature

if TYPE_CHECKING:
    # Stub-only type of test client responses (has .json()); it does not exist at runtime.
    from rest_framework.response import _MonkeyPatchedResponse

pytestmark = pytest.mark.django_db

URL = reverse("stripe-webhook")

CaptureOnCommit = Callable[[], AbstractContextManager[list[Callable[[], object]]]]
PERIOD_END = 1_900_000_000


@pytest.fixture
def stripe_subscription() -> Iterator[MagicMock]:
    """What Stripe answers when the service re-fetches a subscription."""
    with patch("apps.billing.stripe_gateway.retrieve_subscription") as retrieve:
        yield retrieve


def _remote_subscription(
    *,
    plan: MembershipPlan,
    user_id: int,
    status: str = "active",
    subscription_id: str = "sub_1",
    cancel_at_period_end: bool = False,
    canceled_at: int | None = None,
    metadata: dict[str, str] | None = None,
) -> stripe.Subscription:
    return stripe.Subscription.construct_from(
        {
            "id": subscription_id,
            "object": "subscription",
            "status": status,
            "cancel_at_period_end": cancel_at_period_end,
            "canceled_at": canceled_at,
            "metadata": (
                {"user_id": str(user_id), "plan_id": str(plan.pk)} if metadata is None else metadata
            ),
            "items": {
                "object": "list",
                "data": [
                    {"id": "si_1", "object": "subscription_item", "current_period_end": PERIOD_END}
                ],
            },
        },
        "sk_test_dummy_key_for_tests",
    )


def _invoice(
    *, invoice_id: str = "in_1", subscription_id: str | None = "sub_1", amount: int = 2500
) -> dict[str, Any]:
    return {
        "id": invoice_id,
        "object": "invoice",
        "currency": "eur",
        "amount_paid": amount,
        "amount_due": amount,
        "status_transitions": {"paid_at": PERIOD_END},
        "parent": (
            None
            if subscription_id is None
            else {"subscription_details": {"subscription": subscription_id}}
        ),
    }


def _send(
    client: APIClient, event_type: str, data_object: dict[str, Any], event_id: str = "evt_1"
) -> "_MonkeyPatchedResponse":
    payload = json.dumps(
        {"id": event_id, "object": "event", "type": event_type, "data": {"object": data_object}}
    ).encode()
    return client.post(
        URL,
        payload,
        content_type="application/json",
        HTTP_STRIPE_SIGNATURE=stripe_signature(payload),
    )


# Signature and idempotency


def test_missing_signature_returns_400(anonymous_client: APIClient) -> None:
    response = anonymous_client.post(URL, b"{}", content_type="application/json")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_signature"


def test_invalid_signature_returns_400_and_stores_nothing(anonymous_client: APIClient) -> None:
    response = anonymous_client.post(
        URL, b'{"id": "evt_1"}', content_type="application/json", HTTP_STRIPE_SIGNATURE="t=1,v1=x"
    )

    assert response.status_code == 400
    assert not StripeEvent.objects.exists()


def test_unhandled_event_type_is_stored_and_acknowledged(anonymous_client: APIClient) -> None:
    response = _send(anonymous_client, "customer.created", {"id": "cus_1", "object": "customer"})

    assert response.status_code == 200
    event = StripeEvent.objects.get(stripe_event_id="evt_1")
    assert event.event_type == "customer.created"
    assert event.payload["data"]["object"]["id"] == "cus_1"
    assert event.processed_at is not None


def test_duplicate_event_is_acknowledged_and_skipped(
    anonymous_client: APIClient, stripe_subscription: MagicMock
) -> None:
    plan = MembershipPlanFactory.create()
    stripe_subscription.return_value = _remote_subscription(
        plan=plan, user_id=UserFactory.create().pk
    )
    body = {"id": "sub_1", "object": "subscription"}

    first = _send(anonymous_client, "customer.subscription.created", body)
    second = _send(anonymous_client, "customer.subscription.created", body)

    assert first.json() == {"received": True, "duplicate": False}
    assert second.json() == {"received": True, "duplicate": True}
    stripe_subscription.assert_called_once()
    assert StripeEvent.objects.count() == 1


def test_failed_handling_rolls_back_so_stripe_can_retry(anonymous_client: APIClient) -> None:
    # The invoice arrives before its subscription exists locally.
    anonymous_client.raise_request_exception = False

    failed = _send(anonymous_client, "invoice.paid", _invoice(subscription_id="sub_late"))

    assert failed.status_code == 500
    assert not StripeEvent.objects.exists()

    # Stripe retries the same event after the subscription has been synced.
    SubscriptionFactory.create(stripe_subscription_id="sub_late")
    retried = _send(anonymous_client, "invoice.paid", _invoice(subscription_id="sub_late"))

    assert retried.status_code == 200
    assert Payment.objects.filter(stripe_invoice_id="in_1").exists()


# Subscriptions


def test_subscription_created_creates_local_subscription_and_member_role(
    anonymous_client: APIClient, stripe_subscription: MagicMock
) -> None:
    user = UserFactory.create()
    plan = MembershipPlanFactory.create()
    stripe_subscription.return_value = _remote_subscription(plan=plan, user_id=user.pk)

    _send(anonymous_client, "customer.subscription.created", {"id": "sub_1"})

    subscription = Subscription.objects.get(stripe_subscription_id="sub_1")
    assert (subscription.user, subscription.plan, subscription.club) == (user, plan, plan.club)
    assert subscription.status == SubscriptionStatus.ACTIVE
    assert subscription.current_period_end == datetime.fromtimestamp(PERIOD_END, tz=UTC)
    assert get_role(user=user, club=plan.club) == MembershipRole.MEMBER


def test_state_is_re_fetched_instead_of_trusting_the_event_body(
    anonymous_client: APIClient, stripe_subscription: MagicMock
) -> None:
    subscription = SubscriptionFactory.create(
        stripe_subscription_id="sub_1", status=SubscriptionStatus.ACTIVE
    )
    # An old, delayed event still says "active", but Stripe now says "past_due".
    stripe_subscription.return_value = _remote_subscription(
        plan=subscription.plan, user_id=subscription.user_id, status="past_due"
    )

    _send(anonymous_client, "customer.subscription.updated", {"id": "sub_1", "status": "active"})

    subscription.refresh_from_db()
    assert subscription.status == SubscriptionStatus.PAST_DUE


@pytest.mark.parametrize(
    ("stripe_status", "local_status"),
    [
        ("incomplete", SubscriptionStatus.INCOMPLETE),
        ("unpaid", SubscriptionStatus.PAST_DUE),
        ("incomplete_expired", SubscriptionStatus.CANCELED),
    ],
)
def test_stripe_statuses_are_mapped(
    anonymous_client: APIClient,
    stripe_subscription: MagicMock,
    stripe_status: str,
    local_status: str,
) -> None:
    plan = MembershipPlanFactory.create()
    stripe_subscription.return_value = _remote_subscription(
        plan=plan, user_id=UserFactory.create().pk, status=stripe_status
    )

    _send(anonymous_client, "customer.subscription.updated", {"id": "sub_1"})

    assert Subscription.objects.get(stripe_subscription_id="sub_1").status == local_status


@pytest.mark.parametrize("stripe_status", ["trialing", "paused"])
def test_unsupported_statuses_are_ignored(
    anonymous_client: APIClient, stripe_subscription: MagicMock, stripe_status: str
) -> None:
    plan = MembershipPlanFactory.create()
    stripe_subscription.return_value = _remote_subscription(
        plan=plan, user_id=UserFactory.create().pk, status=stripe_status
    )

    response = _send(anonymous_client, "customer.subscription.created", {"id": "sub_1"})

    assert response.status_code == 200
    assert not Subscription.objects.exists()


def test_subscription_without_clubpass_metadata_is_ignored(
    anonymous_client: APIClient, stripe_subscription: MagicMock
) -> None:
    stripe_subscription.return_value = _remote_subscription(
        plan=MembershipPlanFactory.create(), user_id=0, metadata={}
    )

    response = _send(anonymous_client, "customer.subscription.created", {"id": "sub_1"})

    assert response.status_code == 200
    assert not Subscription.objects.exists()


def test_scheduled_cancellation_is_recorded(
    anonymous_client: APIClient, stripe_subscription: MagicMock
) -> None:
    subscription = SubscriptionFactory.create(stripe_subscription_id="sub_1")
    stripe_subscription.return_value = _remote_subscription(
        plan=subscription.plan, user_id=subscription.user_id, cancel_at_period_end=True
    )

    _send(anonymous_client, "customer.subscription.updated", {"id": "sub_1"})

    subscription.refresh_from_db()
    assert subscription.cancel_at_period_end is True
    assert subscription.status == SubscriptionStatus.ACTIVE


def test_canceled_subscription_removes_member_role(
    anonymous_client: APIClient, stripe_subscription: MagicMock
) -> None:
    subscription = SubscriptionFactory.create(stripe_subscription_id="sub_1")
    ClubMembershipFactory.create(
        user=subscription.user, club=subscription.club, role=MembershipRole.MEMBER
    )
    stripe_subscription.return_value = _remote_subscription(
        plan=subscription.plan,
        user_id=subscription.user_id,
        status="canceled",
        canceled_at=PERIOD_END,
    )

    _send(anonymous_client, "customer.subscription.deleted", {"id": "sub_1"})

    subscription.refresh_from_db()
    assert subscription.status == SubscriptionStatus.CANCELED
    assert subscription.canceled_at == datetime.fromtimestamp(PERIOD_END, tz=UTC)
    assert get_role(user=subscription.user, club=subscription.club) is None


@pytest.mark.parametrize("role", [MembershipRole.OWNER, MembershipRole.ADMIN])
def test_subscription_changes_never_touch_owner_or_admin_roles(
    anonymous_client: APIClient, stripe_subscription: MagicMock, role: str
) -> None:
    subscription = SubscriptionFactory.create(stripe_subscription_id="sub_1")
    ClubMembershipFactory.create(user=subscription.user, club=subscription.club, role=role)
    stripe_subscription.return_value = _remote_subscription(
        plan=subscription.plan, user_id=subscription.user_id, status="canceled"
    )

    _send(anonymous_client, "customer.subscription.deleted", {"id": "sub_1"})

    membership = ClubMembership.objects.get(user=subscription.user, club=subscription.club)
    assert membership.role == role


# Invoices


def test_invoice_paid_creates_succeeded_payment(anonymous_client: APIClient) -> None:
    subscription = SubscriptionFactory.create(stripe_subscription_id="sub_1")

    _send(anonymous_client, "invoice.paid", _invoice(amount=2500))

    payment = Payment.objects.get(stripe_invoice_id="in_1")
    assert payment.subscription == subscription
    assert payment.status == PaymentStatus.SUCCEEDED
    assert payment.amount_display == "25.00 EUR"
    assert payment.paid_at == datetime.fromtimestamp(PERIOD_END, tz=UTC)


def test_invoice_payment_failed_creates_failed_payment(anonymous_client: APIClient) -> None:
    SubscriptionFactory.create(stripe_subscription_id="sub_1")

    _send(anonymous_client, "invoice.payment_failed", _invoice())

    payment = Payment.objects.get(stripe_invoice_id="in_1")
    assert payment.status == PaymentStatus.FAILED
    assert payment.paid_at is None


def test_retried_invoice_updates_the_same_payment(anonymous_client: APIClient) -> None:
    SubscriptionFactory.create(stripe_subscription_id="sub_1")

    _send(anonymous_client, "invoice.payment_failed", _invoice(), event_id="evt_1")
    _send(anonymous_client, "invoice.paid", _invoice(), event_id="evt_2")

    assert Payment.objects.count() == 1
    assert Payment.objects.get().status == PaymentStatus.SUCCEEDED


def test_late_failure_does_not_undo_a_successful_payment(anonymous_client: APIClient) -> None:
    subscription = SubscriptionFactory.create(stripe_subscription_id="sub_1")
    PaymentFactory.create(subscription=subscription, stripe_invoice_id="in_1")

    _send(anonymous_client, "invoice.payment_failed", _invoice())

    assert Payment.objects.get().status == PaymentStatus.SUCCEEDED


def test_invoice_without_subscription_is_ignored(anonymous_client: APIClient) -> None:
    response = _send(anonymous_client, "invoice.paid", _invoice(subscription_id=None))

    assert response.status_code == 200
    assert not Payment.objects.exists()


# Receipt email


def test_paid_invoice_queues_receipt_only_after_commit(
    anonymous_client: APIClient, django_capture_on_commit_callbacks: CaptureOnCommit
) -> None:
    SubscriptionFactory.create(stripe_subscription_id="sub_1")

    with django_capture_on_commit_callbacks() as callbacks:
        _send(anonymous_client, "invoice.paid", _invoice())

    # Nothing is sent while the webhook transaction is still open.
    assert mail.outbox == []
    assert len(callbacks) == 1

    callbacks[0]()  # what Django runs once the transaction commits

    assert len(mail.outbox) == 1


def test_failed_invoice_queues_no_receipt(
    anonymous_client: APIClient, django_capture_on_commit_callbacks: CaptureOnCommit
) -> None:
    SubscriptionFactory.create(stripe_subscription_id="sub_1")

    with django_capture_on_commit_callbacks() as callbacks:
        _send(anonymous_client, "invoice.payment_failed", _invoice())

    assert callbacks == []
