from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest
import stripe
from django.conf import settings
from django.core import mail

from apps.billing import tasks
from apps.billing.models import Subscription, SubscriptionStatus
from apps.billing.services import resync_overdue_subscriptions, send_renewal_reminders
from tests.factories import SubscriptionFactory

pytestmark = pytest.mark.django_db

NOW = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)


def _subscription_ending_in(days: float, **kwargs: object) -> Subscription:
    return SubscriptionFactory.create(current_period_end=NOW + timedelta(days=days), **kwargs)


# Renewal reminders


def test_reminder_is_sent_when_renewal_is_within_three_days() -> None:
    subscription = _subscription_ending_in(
        2,
        user__email="ann@example.com",
        plan__club__name="Riverside Runners",
        plan__name="Standard",
    )

    assert send_renewal_reminders(now=NOW) == 1

    email = mail.outbox[0]
    assert email.to == ["ann@example.com"]
    assert email.subject == "Your Riverside Runners membership renews on 2026-12-03"
    assert "Standard (25.00 EUR)" in email.body
    subscription.refresh_from_db()
    assert subscription.reminder_sent_for_period_end == subscription.current_period_end


def test_reminder_window_includes_exactly_three_days() -> None:
    _subscription_ending_in(3)

    assert send_renewal_reminders(now=NOW) == 1


@pytest.mark.parametrize("days", [3.5, 10, -1])
def test_no_reminder_outside_the_window(days: float) -> None:
    _subscription_ending_in(days)

    assert send_renewal_reminders(now=NOW) == 0
    assert mail.outbox == []


def test_no_reminder_when_subscription_is_set_to_cancel() -> None:
    _subscription_ending_in(2, cancel_at_period_end=True)

    assert send_renewal_reminders(now=NOW) == 0


@pytest.mark.parametrize(
    "status",
    [SubscriptionStatus.PAST_DUE, SubscriptionStatus.INCOMPLETE, SubscriptionStatus.CANCELED],
)
def test_no_reminder_for_subscriptions_that_are_not_active(status: str) -> None:
    _subscription_ending_in(2, status=status)

    assert send_renewal_reminders(now=NOW) == 0


def test_reminder_is_sent_once_per_billing_period() -> None:
    _subscription_ending_in(2)

    send_renewal_reminders(now=NOW)
    second_run = send_renewal_reminders(now=NOW + timedelta(hours=24))

    assert second_run == 0
    assert len(mail.outbox) == 1


def test_next_period_gets_a_new_reminder() -> None:
    subscription = _subscription_ending_in(2)
    # A reminder went out for the previous period; the subscription has since renewed.
    subscription.reminder_sent_for_period_end = NOW - timedelta(days=28)
    subscription.save()

    assert send_renewal_reminders(now=NOW) == 1


# Nightly re-sync from Stripe


@pytest.fixture
def sync_mock() -> Iterator[MagicMock]:
    with patch("apps.billing.services.sync_subscription") as sync:
        yield sync


@pytest.mark.parametrize("status", [SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE])
def test_overdue_live_subscriptions_are_re_synced(sync_mock: MagicMock, status: str) -> None:
    _subscription_ending_in(-1, status=status, stripe_subscription_id="sub_overdue")

    assert resync_overdue_subscriptions(now=NOW) == 1
    sync_mock.assert_called_once_with(stripe_subscription_id="sub_overdue")


def test_current_and_finished_subscriptions_are_left_alone(sync_mock: MagicMock) -> None:
    _subscription_ending_in(5)
    _subscription_ending_in(-1, status=SubscriptionStatus.CANCELED)
    _subscription_ending_in(-1, status=SubscriptionStatus.INCOMPLETE)

    assert resync_overdue_subscriptions(now=NOW) == 0
    sync_mock.assert_not_called()


def test_resync_never_cancels_locally(sync_mock: MagicMock) -> None:
    # If Stripe says nothing changed, the local row must stay exactly as it was.
    subscription = _subscription_ending_in(-1)

    resync_overdue_subscriptions(now=NOW)

    subscription.refresh_from_db()
    assert subscription.status == SubscriptionStatus.ACTIVE


def test_one_stripe_failure_does_not_stop_the_others(sync_mock: MagicMock) -> None:
    _subscription_ending_in(-1, stripe_subscription_id="sub_broken")
    _subscription_ending_in(-2, stripe_subscription_id="sub_fine")

    def fail_for_broken(stripe_subscription_id: str) -> None:
        if stripe_subscription_id == "sub_broken":
            raise stripe.APIConnectionError("Stripe is down")

    sync_mock.side_effect = fail_for_broken

    assert resync_overdue_subscriptions(now=NOW) == 1
    assert sync_mock.call_count == 2


# Tasks and schedule


def test_beat_tasks_call_their_services() -> None:
    with (
        patch("apps.billing.services.send_renewal_reminders", return_value=4) as reminders,
        patch("apps.billing.services.resync_overdue_subscriptions", return_value=2) as resync,
    ):
        assert tasks.send_renewal_reminders.delay().get() == 4
        assert tasks.resync_overdue_subscriptions.delay().get() == 2

    reminders.assert_called_once_with()
    resync.assert_called_once_with()


def test_beat_schedule_points_at_real_tasks() -> None:
    scheduled = {entry["task"] for entry in settings.CELERY_BEAT_SCHEDULE.values()}

    assert scheduled == {
        tasks.send_renewal_reminders.name,
        tasks.resync_overdue_subscriptions.name,
    }
