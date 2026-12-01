from datetime import datetime, timedelta

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.billing.models import SubscriptionStatus
from apps.clubs.models import MembershipRole
from apps.events.models import EventKind, Registration
from apps.events.selectors import event_list
from apps.events.services import (
    cancel_registration,
    create_event,
    register_for_event,
    update_event,
)
from tests.factories import (
    ClubFactory,
    ClubMembershipFactory,
    EventFactory,
    RegistrationFactory,
    SubscriptionFactory,
    UserFactory,
)

pytestmark = pytest.mark.django_db


def _past() -> datetime:
    return timezone.now() - timedelta(hours=1)


# Create and update


def test_create_event() -> None:
    club = ClubFactory.create()
    starts_at = timezone.now() + timedelta(days=3)

    event = create_event(club=club, title="Spring 10K", kind=EventKind.RACE, starts_at=starts_at)

    assert event.club == club
    assert event.is_paid is False


def test_update_event_changes_only_given_fields() -> None:
    event = EventFactory.create(title="Old", location="Park")

    update_event(event=event, title="New", is_paid=True)

    event.refresh_from_db()
    assert (event.title, event.location, event.is_paid) == ("New", "Park", True)


# Register


def test_anyone_can_register_for_free_event() -> None:
    event = EventFactory.create(is_paid=False)

    registration = register_for_event(user=UserFactory.create(), event=event, category="M40")

    assert registration.category == "M40"


def test_paid_event_without_subscription_raises_subscription_required() -> None:
    event = EventFactory.create(is_paid=True)

    with pytest.raises(ValidationError) as error:
        register_for_event(user=UserFactory.create(), event=event)

    assert error.value.code == "subscription_required"


def test_paid_event_with_active_subscription() -> None:
    subscription = SubscriptionFactory.create(status=SubscriptionStatus.ACTIVE)
    event = EventFactory.create(club=subscription.club, is_paid=True)

    register_for_event(user=subscription.user, event=event)

    assert Registration.objects.filter(user=subscription.user, event=event).exists()


def test_paid_event_with_past_due_subscription_is_refused() -> None:
    subscription = SubscriptionFactory.create(status=SubscriptionStatus.PAST_DUE)
    event = EventFactory.create(club=subscription.club, is_paid=True)

    with pytest.raises(ValidationError) as error:
        register_for_event(user=subscription.user, event=event)

    assert error.value.code == "subscription_required"


def test_subscription_in_other_club_does_not_count() -> None:
    subscription = SubscriptionFactory.create(status=SubscriptionStatus.ACTIVE)
    event = EventFactory.create(is_paid=True)

    with pytest.raises(ValidationError):
        register_for_event(user=subscription.user, event=event)


@pytest.mark.parametrize("role", [MembershipRole.OWNER, MembershipRole.ADMIN])
def test_owner_and_admin_attend_paid_event_without_subscription(role: str) -> None:
    membership = ClubMembershipFactory.create(role=role)
    event = EventFactory.create(club=membership.club, is_paid=True)

    register_for_event(user=membership.user, event=event)

    assert Registration.objects.filter(user=membership.user, event=event).exists()


def test_member_role_alone_does_not_unlock_paid_event() -> None:
    membership = ClubMembershipFactory.create(role=MembershipRole.MEMBER)
    event = EventFactory.create(club=membership.club, is_paid=True)

    with pytest.raises(ValidationError) as error:
        register_for_event(user=membership.user, event=event)

    assert error.value.code == "subscription_required"


def test_register_twice_raises_already_registered() -> None:
    registration = RegistrationFactory.create()

    with pytest.raises(ValidationError) as error:
        register_for_event(user=registration.user, event=registration.event)

    assert error.value.code == "already_registered"


def test_register_for_started_event_raises_event_started() -> None:
    event = EventFactory.create(starts_at=_past())

    with pytest.raises(ValidationError) as error:
        register_for_event(user=UserFactory.create(), event=event)

    assert error.value.code == "event_started"


# Cancel


def test_cancel_registration() -> None:
    registration = RegistrationFactory.create()

    cancel_registration(user=registration.user, event=registration.event)

    assert not Registration.objects.filter(pk=registration.pk).exists()


def test_cancel_without_registration_raises_not_registered() -> None:
    with pytest.raises(ValidationError) as error:
        cancel_registration(user=UserFactory.create(), event=EventFactory.create())

    assert error.value.code == "not_registered"


def test_cancel_after_start_raises_event_started() -> None:
    registration = RegistrationFactory.create(event=EventFactory.create(starts_at=_past()))

    with pytest.raises(ValidationError) as error:
        cancel_registration(user=registration.user, event=registration.event)

    assert error.value.code == "event_started"
    assert Registration.objects.filter(pk=registration.pk).exists()


# Selector


def test_event_list_filters_by_kind_and_upcoming() -> None:
    club = ClubFactory.create()
    upcoming_race = EventFactory.create(club=club, kind=EventKind.RACE)
    EventFactory.create(club=club, kind=EventKind.RACE, starts_at=_past())
    upcoming_training = EventFactory.create(club=club, kind=EventKind.TRAINING)
    EventFactory.create()

    assert list(event_list(club=club, kind=EventKind.RACE, upcoming=True)) == [upcoming_race]
    assert set(event_list(club=club, upcoming=True)) == {upcoming_race, upcoming_training}
    assert event_list(club=club).count() == 3
