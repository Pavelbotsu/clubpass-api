from datetime import UTC, datetime

import pytest
from django.db import IntegrityError, transaction

from apps.events.models import Registration
from tests.factories import EventFactory, RegistrationFactory, ResultFactory, UserFactory

pytestmark = pytest.mark.django_db


# Event


def test_invalid_event_kind_rejected_by_db() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        EventFactory.create(kind="party")


def test_event_str() -> None:
    event = EventFactory.create(
        title="Spring 10K", starts_at=datetime(2026, 4, 12, 9, 0, tzinfo=UTC)
    )

    assert str(event) == "Spring 10K (2026-04-12)"


# Registration


def test_user_cannot_register_twice_for_same_event() -> None:
    registration = RegistrationFactory.create()

    with pytest.raises(IntegrityError), transaction.atomic():
        RegistrationFactory.create(event=registration.event, user=registration.user)


def test_user_can_register_for_different_events() -> None:
    user = UserFactory.create()

    RegistrationFactory.create(user=user)
    RegistrationFactory.create(user=user)

    assert user.registrations.count() == 2


def test_registrations_deleted_with_event() -> None:
    registration = RegistrationFactory.create()

    registration.event.delete()

    assert not Registration.objects.filter(pk=registration.pk).exists()


def test_registration_str() -> None:
    registration = RegistrationFactory.create(
        user=UserFactory.create(email="ann@example.com"),
        event=EventFactory.create(
            title="Spring 10K", starts_at=datetime(2026, 4, 12, 9, 0, tzinfo=UTC)
        ),
    )

    assert str(registration) == "ann@example.com -> Spring 10K (2026-04-12)"


# Result


def test_result_time_must_be_positive() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        ResultFactory.create(time_ms=0)


def test_registration_has_at_most_one_result() -> None:
    result = ResultFactory.create()

    with pytest.raises(IntegrityError), transaction.atomic():
        ResultFactory.create(registration=result.registration)


@pytest.mark.parametrize(
    ("time_ms", "expected"),
    [
        (1, "0:00:00.001"),
        (59_999, "0:00:59.999"),
        (3_723_456, "1:02:03.456"),
        (36_000_000, "10:00:00.000"),
    ],
)
def test_result_formatted_time(time_ms: int, expected: str) -> None:
    result = ResultFactory.build(time_ms=time_ms)

    assert result.formatted_time == expected


def test_result_str() -> None:
    result = ResultFactory.create(
        registration=RegistrationFactory.create(
            user=UserFactory.create(email="ann@example.com"),
            event=EventFactory.create(
                title="Spring 10K", starts_at=datetime(2026, 4, 12, 9, 0, tzinfo=UTC)
            ),
        ),
        time_ms=2_520_000,
    )

    assert str(result) == "ann@example.com -> Spring 10K (2026-04-12): 0:42:00.000"
