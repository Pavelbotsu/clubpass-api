"""Leaderboard tests. Spec: rank results per event and category by time, ties share a rank."""

from collections.abc import Callable
from contextlib import AbstractContextManager

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.events.models import Event, Result
from apps.events.selectors import event_leaderboard
from tests.factories import EventFactory, RegistrationFactory, ResultFactory, UserFactory

pytestmark = pytest.mark.django_db

AssertNumQueries = Callable[[int], AbstractContextManager[object]]


def _result(event: Event, email: str, time_ms: int, category: str = "") -> Result:
    return ResultFactory.create(
        registration=RegistrationFactory.create(
            event=event, user=UserFactory.create(email=email), category=category
        ),
        time_ms=time_ms,
    )


def _rows(event: Event, category: str | None = None) -> list[tuple[str, str, int]]:
    """(category, email, rank) for each leaderboard row, in the order the selector returns."""
    return [
        (row.registration.category, row.registration.user.email, row.rank)
        for row in event_leaderboard(event=event, category=category)
    ]


# Selector: ranking


def test_faster_time_ranks_higher() -> None:
    event = EventFactory.create()
    _result(event, "slow@example.com", 3_000_000)
    _result(event, "fast@example.com", 1_000_000)
    _result(event, "middle@example.com", 2_000_000)

    assert _rows(event) == [
        ("", "fast@example.com", 1),
        ("", "middle@example.com", 2),
        ("", "slow@example.com", 3),
    ]


def test_ties_share_a_rank_and_the_next_rank_is_skipped() -> None:
    # Standard competition ranking ("1224"): two people share 1st, the next one is 3rd.
    event = EventFactory.create()
    _result(event, "a@example.com", 1_000_000)
    _result(event, "b@example.com", 1_000_000)
    _result(event, "c@example.com", 2_000_000)

    assert [rank for _, _, rank in _rows(event)] == [1, 1, 3]


def test_tied_rows_are_ordered_by_email_so_the_order_is_stable() -> None:
    event = EventFactory.create()
    _result(event, "zoe@example.com", 1_000_000)
    _result(event, "adam@example.com", 1_000_000)

    assert [email for _, email, _ in _rows(event)] == ["adam@example.com", "zoe@example.com"]


def test_each_category_is_ranked_separately() -> None:
    event = EventFactory.create()
    _result(event, "m1@example.com", 1_500_000, category="M40")
    _result(event, "w1@example.com", 1_800_000, category="W")
    _result(event, "m2@example.com", 1_900_000, category="M40")
    _result(event, "w2@example.com", 2_000_000, category="W")

    assert _rows(event) == [
        ("M40", "m1@example.com", 1),
        ("M40", "m2@example.com", 2),
        ("W", "w1@example.com", 1),
        ("W", "w2@example.com", 2),
    ]


def test_results_without_category_form_their_own_group() -> None:
    event = EventFactory.create()
    _result(event, "open@example.com", 2_000_000)
    _result(event, "m40@example.com", 1_000_000, category="M40")

    assert _rows(event) == [("", "open@example.com", 1), ("M40", "m40@example.com", 1)]


# Selector: filtering and scope


def test_category_filter_keeps_only_that_category_with_its_ranks() -> None:
    event = EventFactory.create()
    _result(event, "w1@example.com", 1_000_000, category="W")
    _result(event, "m1@example.com", 1_500_000, category="M40")
    _result(event, "m2@example.com", 1_600_000, category="M40")

    assert _rows(event, category="M40") == [
        ("M40", "m1@example.com", 1),
        ("M40", "m2@example.com", 2),
    ]


def test_unknown_category_gives_an_empty_leaderboard() -> None:
    event = EventFactory.create()
    _result(event, "a@example.com", 1_000_000, category="M40")

    assert _rows(event, category="W70") == []


def test_other_events_are_not_included() -> None:
    event = EventFactory.create()
    _result(event, "mine@example.com", 2_000_000)
    _result(EventFactory.create(), "other@example.com", 1_000_000)

    assert _rows(event) == [("", "mine@example.com", 1)]


def test_registrations_without_a_result_are_not_included() -> None:
    event = EventFactory.create()
    _result(event, "finished@example.com", 2_000_000)
    RegistrationFactory.create(event=event)

    assert len(_rows(event)) == 1


def test_event_without_results_gives_an_empty_leaderboard() -> None:
    assert _rows(EventFactory.create()) == []


# Selector: computed by the database


def test_ranks_are_computed_with_a_window_function() -> None:
    sql = str(event_leaderboard(event=EventFactory.create()).query).upper()

    assert "RANK()" in sql
    assert "OVER" in sql


def test_leaderboard_with_participants_is_one_query(
    django_assert_num_queries: AssertNumQueries,
) -> None:
    event = EventFactory.create()
    for index in range(5):
        _result(event, f"runner{index}@example.com", 1_000_000 + index)

    with django_assert_num_queries(1):
        _rows(event)


# Endpoint: GET /api/v1/clubs/{slug}/events/{id}/leaderboard/


def _url(event: Event) -> str:
    return reverse("events:leaderboard", args=[event.club.slug, event.pk])


def test_leaderboard_endpoint_returns_ranked_entries(user_client: APIClient) -> None:
    event = EventFactory.create()
    named = _result(event, "ann@example.com", 3_723_456, category="W")
    named.registration.user.first_name = "Ann"
    named.registration.user.last_name = "Smith"
    named.registration.user.save()
    unnamed = _result(event, "bob@example.com", 4_000_000, category="W")

    response = user_client.get(_url(event))

    assert response.status_code == 200
    assert response.json()["count"] == 2
    assert response.json()["results"] == [
        {
            "rank": 1,
            "category": "W",
            "participant": "Ann Smith",
            "time_ms": 3_723_456,
            "time": "1:02:03.456",
        },
        {
            "rank": 2,
            "category": "W",
            # No name set: fall back to a neutral label, never the email address.
            "participant": f"Participant {unnamed.registration.user_id}",
            "time_ms": 4_000_000,
            "time": "1:06:40.000",
        },
    ]


def test_leaderboard_endpoint_filters_by_category(user_client: APIClient) -> None:
    event = EventFactory.create()
    _result(event, "m@example.com", 1_000_000, category="M40")
    _result(event, "w@example.com", 1_000_000, category="W")

    response = user_client.get(_url(event), {"category": "M40"})

    assert [entry["category"] for entry in response.json()["results"]] == ["M40"]


def test_leaderboard_endpoint_has_no_n_plus_one(
    user_client: APIClient, django_assert_num_queries: AssertNumQueries
) -> None:
    event = EventFactory.create()
    for index in range(5):
        _result(event, f"runner{index}@example.com", 1_000_000 + index)

    # User from the JWT, club, event, count, one page of ranked results.
    with django_assert_num_queries(5):
        response = user_client.get(_url(event))

    assert response.status_code == 200


def test_leaderboard_of_event_in_other_club_returns_404(user_client: APIClient) -> None:
    event = EventFactory.create()
    other_event = EventFactory.create()

    response = user_client.get(
        reverse("events:leaderboard", args=[event.club.slug, other_event.pk])
    )

    assert response.status_code == 404


def test_leaderboard_requires_auth(anonymous_client: APIClient) -> None:
    assert anonymous_client.get(_url(EventFactory.create())).status_code == 401
