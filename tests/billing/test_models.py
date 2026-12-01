import pytest
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError

from apps.billing.models import (
    PaymentStatus,
    Subscription,
    SubscriptionStatus,
    format_cents,
)
from tests.factories import (
    ClubFactory,
    MembershipPlanFactory,
    PaymentFactory,
    StripeEventFactory,
    SubscriptionFactory,
    UserFactory,
)

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("amount_cents", "currency", "expected"),
    [
        (2500, "eur", "25.00 EUR"),
        (1999, "pln", "19.99 PLN"),
        (5, "eur", "0.05 EUR"),
        (0, "eur", "0.00 EUR"),
    ],
)
def test_format_cents(amount_cents: int, currency: str, expected: str) -> None:
    assert format_cents(amount_cents, currency) == expected


# MembershipPlan


def test_plan_price_must_be_positive() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        MembershipPlanFactory.create(price_cents=0)


def test_plan_currency_must_be_eur_or_pln() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        MembershipPlanFactory.create(currency="usd")


def test_plan_interval_must_be_valid() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        MembershipPlanFactory.create(interval="week")


def test_plan_name_unique_within_club() -> None:
    plan = MembershipPlanFactory.create(name="Standard")

    with pytest.raises(IntegrityError), transaction.atomic():
        MembershipPlanFactory.create(club=plan.club, name="Standard")


def test_plan_name_reusable_across_clubs() -> None:
    MembershipPlanFactory.create(name="Standard")
    MembershipPlanFactory.create(name="Standard")


def test_plan_stripe_price_id_unique_when_set() -> None:
    MembershipPlanFactory.create(stripe_price_id="price_123")

    with pytest.raises(IntegrityError), transaction.atomic():
        MembershipPlanFactory.create(stripe_price_id="price_123")


def test_plans_without_stripe_price_id_do_not_conflict() -> None:
    MembershipPlanFactory.create(stripe_price_id="")
    MembershipPlanFactory.create(stripe_price_id="")


def test_cannot_delete_plan_with_subscriptions() -> None:
    subscription = SubscriptionFactory.create()

    with pytest.raises(ProtectedError):
        subscription.plan.delete()


def test_plan_str_and_price_display() -> None:
    plan = MembershipPlanFactory.create(
        club=ClubFactory.create(name="Riverside Runners"), name="Standard", price_cents=2500
    )

    assert str(plan) == "Riverside Runners: Standard"
    assert plan.price_display == "25.00 EUR"


# Subscription


def test_subscription_status_defaults_to_incomplete() -> None:
    plan = MembershipPlanFactory.create()

    subscription = Subscription.objects.create(
        user=UserFactory.create(), club=plan.club, plan=plan, stripe_subscription_id="sub_1"
    )

    assert subscription.status == SubscriptionStatus.INCOMPLETE


def test_invalid_subscription_status_rejected_by_db() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        SubscriptionFactory.create(status="paused")


@pytest.mark.parametrize("live_status", [SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE])
def test_user_cannot_have_two_live_subscriptions_in_same_club(live_status: str) -> None:
    existing = SubscriptionFactory.create(status=live_status)

    with pytest.raises(IntegrityError), transaction.atomic():
        SubscriptionFactory.create(
            user=existing.user, plan=MembershipPlanFactory.create(club=existing.club)
        )


def test_user_can_resubscribe_after_cancellation() -> None:
    canceled = SubscriptionFactory.create(status=SubscriptionStatus.CANCELED)

    SubscriptionFactory.create(user=canceled.user, plan=canceled.plan)


def test_incomplete_subscription_does_not_block_new_one() -> None:
    abandoned = SubscriptionFactory.create(status=SubscriptionStatus.INCOMPLETE)

    SubscriptionFactory.create(user=abandoned.user, plan=abandoned.plan)


def test_user_can_subscribe_in_different_clubs() -> None:
    user = UserFactory.create()

    SubscriptionFactory.create(user=user)
    SubscriptionFactory.create(user=user)

    assert user.subscriptions.count() == 2


def test_subscription_stripe_id_is_unique() -> None:
    SubscriptionFactory.create(stripe_subscription_id="sub_123")

    with pytest.raises(IntegrityError), transaction.atomic():
        SubscriptionFactory.create(stripe_subscription_id="sub_123")


def test_cannot_delete_user_with_subscriptions() -> None:
    subscription = SubscriptionFactory.create()

    with pytest.raises(ProtectedError):
        subscription.user.delete()


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (SubscriptionStatus.ACTIVE, True),
        (SubscriptionStatus.PAST_DUE, False),
        (SubscriptionStatus.INCOMPLETE, False),
        (SubscriptionStatus.CANCELED, False),
    ],
)
def test_subscription_is_active_only_when_status_active(status: str, expected: bool) -> None:
    subscription = SubscriptionFactory.build(status=status)

    assert subscription.is_active is expected


def test_subscription_str() -> None:
    subscription = SubscriptionFactory.create(
        user=UserFactory.create(email="ann@example.com"),
        plan=MembershipPlanFactory.create(
            club=ClubFactory.create(name="Riverside Runners"), name="Standard"
        ),
    )

    assert str(subscription) == "ann@example.com - Riverside Runners: Standard (active)"


# Payment


def test_payment_amount_cannot_be_negative() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        PaymentFactory.create(amount_cents=-1)


def test_payment_amount_can_be_zero() -> None:
    payment = PaymentFactory.create(amount_cents=0)

    assert payment.amount_display == "0.00 EUR"


def test_payment_invoice_id_is_unique() -> None:
    PaymentFactory.create(stripe_invoice_id="in_123")

    with pytest.raises(IntegrityError), transaction.atomic():
        PaymentFactory.create(stripe_invoice_id="in_123")


def test_succeeded_payment_requires_paid_at() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        PaymentFactory.create(status=PaymentStatus.SUCCEEDED, paid_at=None)


def test_failed_payment_may_lack_paid_at() -> None:
    PaymentFactory.create(status=PaymentStatus.FAILED, paid_at=None)


def test_payment_str() -> None:
    payment = PaymentFactory.create(stripe_invoice_id="in_123", amount_cents=2500)

    assert str(payment) == "in_123: 25.00 EUR (succeeded)"


# StripeEvent


def test_stripe_event_id_is_unique() -> None:
    StripeEventFactory.create(stripe_event_id="evt_123")

    with pytest.raises(IntegrityError), transaction.atomic():
        StripeEventFactory.create(stripe_event_id="evt_123")


def test_stripe_event_str() -> None:
    event = StripeEventFactory.create(stripe_event_id="evt_123", event_type="invoice.paid")

    assert str(event) == "invoice.paid (evt_123)"
