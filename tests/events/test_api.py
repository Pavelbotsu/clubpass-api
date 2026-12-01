from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.billing.models import SubscriptionStatus
from apps.clubs.models import Club, MembershipRole
from apps.events.models import Event, EventKind, Registration
from tests.factories import (
    ClubFactory,
    EventFactory,
    RegistrationFactory,
    SubscriptionFactory,
)
from tests.helpers import api_client_for, api_client_with_role

pytestmark = pytest.mark.django_db

AssertNumQueries = Callable[[int], AbstractContextManager[object]]


@pytest.fixture
def club() -> Club:
    return ClubFactory.create(slug="riverside")


def _new_event() -> dict[str, object]:
    return {
        "title": "Spring 10K",
        "kind": EventKind.RACE,
        "starts_at": (timezone.now() + timedelta(days=10)).isoformat(),
    }


def _list_url(club: Club) -> str:
    return reverse("events:event-list", args=[club.slug])


def _detail_url(event: Event) -> str:
    return reverse("events:event-detail", args=[event.club.slug, event.pk])


def _registrations_url(event: Event) -> str:
    return reverse("events:registration-list", args=[event.club.slug, event.pk])


def _my_registration_url(event: Event) -> str:
    return reverse("events:my-registration", args=[event.club.slug, event.pk])


# List


def test_list_events_without_n_plus_one(
    user_client: APIClient, club: Club, django_assert_num_queries: AssertNumQueries
) -> None:
    EventFactory.create_batch(3, club=club)
    EventFactory.create()

    # User from the JWT, club, count, page of events.
    with django_assert_num_queries(4):
        response = user_client.get(_list_url(club))

    assert response.status_code == 200
    assert response.json()["count"] == 3


def test_list_events_filters_by_kind_and_upcoming(user_client: APIClient, club: Club) -> None:
    race = EventFactory.create(club=club, kind=EventKind.RACE)
    EventFactory.create(club=club, kind=EventKind.TRAINING)
    EventFactory.create(
        club=club, kind=EventKind.RACE, starts_at=timezone.now() - timedelta(days=1)
    )

    response = user_client.get(_list_url(club), {"kind": "race", "upcoming": "true"})

    assert [event["id"] for event in response.json()["results"]] == [race.pk]


def test_list_events_rejects_unknown_kind(user_client: APIClient, club: Club) -> None:
    response = user_client.get(_list_url(club), {"kind": "party"})

    assert response.status_code == 400
    assert "kind" in response.json()["error"]["details"]


def test_list_events_requires_auth(anonymous_client: APIClient, club: Club) -> None:
    assert anonymous_client.get(_list_url(club)).status_code == 401


# Create


@pytest.mark.parametrize("role", [MembershipRole.OWNER, MembershipRole.ADMIN])
def test_owner_and_admin_create_event(club: Club, role: str) -> None:
    response = api_client_with_role(club, role).post(_list_url(club), _new_event(), format="json")

    assert response.status_code == 201
    assert club.events.filter(title="Spring 10K").exists()


def test_member_cannot_create_event(club: Club) -> None:
    client = api_client_with_role(club, MembershipRole.MEMBER)

    assert client.post(_list_url(club), _new_event(), format="json").status_code == 403


def test_create_event_requires_auth(anonymous_client: APIClient, club: Club) -> None:
    assert anonymous_client.post(_list_url(club), _new_event(), format="json").status_code == 401


@pytest.mark.parametrize(("field", "value"), [("kind", "party"), ("starts_at", "not-a-date")])
def test_create_event_validates_fields(club: Club, field: str, value: str) -> None:
    client = api_client_with_role(club, MembershipRole.OWNER)

    response = client.post(_list_url(club), {**_new_event(), field: value}, format="json")

    assert response.status_code == 400
    assert field in response.json()["error"]["details"]


# Detail and update


def test_get_event(user_client: APIClient, club: Club) -> None:
    event = EventFactory.create(club=club, title="Spring 10K")

    response = user_client.get(_detail_url(event))

    assert response.status_code == 200
    assert response.json()["title"] == "Spring 10K"


def test_event_of_other_club_returns_404(user_client: APIClient, club: Club) -> None:
    other_event = EventFactory.create()

    response = user_client.get(reverse("events:event-detail", args=[club.slug, other_event.pk]))

    assert response.status_code == 404


def test_admin_updates_event(club: Club) -> None:
    event = EventFactory.create(club=club)
    client = api_client_with_role(club, MembershipRole.ADMIN)

    response = client.patch(_detail_url(event), {"is_paid": True}, format="json")

    assert response.status_code == 200
    event.refresh_from_db()
    assert event.is_paid is True


def test_member_cannot_update_event(club: Club) -> None:
    event = EventFactory.create(club=club)
    client = api_client_with_role(club, MembershipRole.MEMBER)

    assert client.patch(_detail_url(event), {"title": "X"}, format="json").status_code == 403


def test_update_event_requires_auth(anonymous_client: APIClient, club: Club) -> None:
    event = EventFactory.create(club=club)

    assert anonymous_client.patch(_detail_url(event), {}, format="json").status_code == 401


# Registrations list


def test_admin_lists_registrations_without_n_plus_one(
    club: Club, django_assert_num_queries: AssertNumQueries
) -> None:
    event = EventFactory.create(club=club)
    RegistrationFactory.create_batch(3, event=event)
    client = api_client_with_role(club, MembershipRole.ADMIN)

    # User from the JWT, club, role check, event, count, page with users joined.
    with django_assert_num_queries(6):
        response = client.get(_registrations_url(event))

    assert response.status_code == 200
    assert response.json()["count"] == 3


def test_member_cannot_list_registrations(club: Club) -> None:
    event = EventFactory.create(club=club)
    client = api_client_with_role(club, MembershipRole.MEMBER)

    assert client.get(_registrations_url(event)).status_code == 403


def test_list_registrations_requires_auth(anonymous_client: APIClient, club: Club) -> None:
    event = EventFactory.create(club=club)

    assert anonymous_client.get(_registrations_url(event)).status_code == 401


# Register and cancel


def test_register_for_free_event(user: User, user_client: APIClient, club: Club) -> None:
    event = EventFactory.create(club=club, is_paid=False)

    response = user_client.post(_my_registration_url(event), {"category": "M40"}, format="json")

    assert response.status_code == 201
    assert response.json()["category"] == "M40"
    assert Registration.objects.filter(user=user, event=event).exists()


def test_register_for_paid_event_without_subscription_returns_400(
    user_client: APIClient, club: Club
) -> None:
    event = EventFactory.create(club=club, is_paid=True)

    response = user_client.post(_my_registration_url(event), {}, format="json")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "subscription_required"


def test_register_for_paid_event_with_active_subscription(club: Club) -> None:
    subscription = SubscriptionFactory.create(plan__club=club, status=SubscriptionStatus.ACTIVE)
    event = EventFactory.create(club=club, is_paid=True)

    response = api_client_for(subscription.user).post(
        _my_registration_url(event), {}, format="json"
    )

    assert response.status_code == 201


def test_register_twice_returns_400(club: Club) -> None:
    registration = RegistrationFactory.create(event=EventFactory.create(club=club))

    response = api_client_for(registration.user).post(
        _my_registration_url(registration.event), {}, format="json"
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "already_registered"


def test_register_rejects_too_long_category(user_client: APIClient, club: Club) -> None:
    event = EventFactory.create(club=club)

    response = user_client.post(_my_registration_url(event), {"category": "x" * 51}, format="json")

    assert response.status_code == 400
    assert "category" in response.json()["error"]["details"]


def test_register_requires_auth(anonymous_client: APIClient, club: Club) -> None:
    event = EventFactory.create(club=club)

    assert anonymous_client.post(_my_registration_url(event), {}, format="json").status_code == 401


def test_cancel_registration(club: Club) -> None:
    registration = RegistrationFactory.create(event=EventFactory.create(club=club))

    response = api_client_for(registration.user).delete(_my_registration_url(registration.event))

    assert response.status_code == 204
    assert not Registration.objects.filter(pk=registration.pk).exists()


def test_cancel_without_registration_returns_400(user_client: APIClient, club: Club) -> None:
    event = EventFactory.create(club=club)

    response = user_client.delete(_my_registration_url(event))

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "not_registered"


def test_cancel_requires_auth(anonymous_client: APIClient, club: Club) -> None:
    event = EventFactory.create(club=club)

    assert anonymous_client.delete(_my_registration_url(event)).status_code == 401
