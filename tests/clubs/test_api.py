from collections.abc import Callable
from contextlib import AbstractContextManager

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.clubs.models import Club, MembershipRole
from apps.clubs.selectors import get_role
from tests.factories import ClubFactory, ClubMembershipFactory, UserFactory
from tests.helpers import api_client_for, api_client_with_role

pytestmark = pytest.mark.django_db

AssertNumQueries = Callable[[int], AbstractContextManager[object]]


@pytest.fixture
def club() -> Club:
    return ClubFactory.create(name="Riverside Runners", slug="riverside")


def _detail_url(club: Club) -> str:
    return reverse("clubs:club-detail", args=[club.slug])


# List and create


def test_list_clubs_is_paginated_without_n_plus_one(
    user_client: APIClient, django_assert_num_queries: AssertNumQueries
) -> None:
    ClubFactory.create_batch(3)

    # 1 user from the JWT, 1 count for pagination, 1 page of clubs.
    with django_assert_num_queries(3):
        response = user_client.get(reverse("clubs:club-list"))

    assert response.status_code == 200
    assert response.json()["count"] == 3
    assert len(response.json()["results"]) == 3


def test_list_clubs_requires_auth(anonymous_client: APIClient) -> None:
    assert anonymous_client.get(reverse("clubs:club-list")).status_code == 401


def test_create_club_makes_creator_owner(user: User, user_client: APIClient) -> None:
    response = user_client.post(
        reverse("clubs:club-list"),
        {"name": "Riverside Runners", "slug": "riverside"},
        format="json",
    )

    assert response.status_code == 201
    club = Club.objects.get(slug="riverside")
    assert get_role(user=user, club=club) == MembershipRole.OWNER


def test_create_club_rejects_taken_slug(user_client: APIClient, club: Club) -> None:
    response = user_client.post(
        reverse("clubs:club-list"), {"name": "Copycat", "slug": club.slug}, format="json"
    )

    assert response.status_code == 400
    assert "slug" in response.json()["error"]["details"]


def test_create_club_requires_name(user_client: APIClient) -> None:
    response = user_client.post(reverse("clubs:club-list"), {"slug": "nameless"}, format="json")

    assert response.status_code == 400
    assert "name" in response.json()["error"]["details"]


def test_create_club_requires_auth(anonymous_client: APIClient) -> None:
    response = anonymous_client.post(
        reverse("clubs:club-list"), {"name": "X", "slug": "x"}, format="json"
    )

    assert response.status_code == 401


# Detail and update


def test_get_club(user_client: APIClient, club: Club) -> None:
    response = user_client.get(_detail_url(club))

    assert response.status_code == 200
    assert response.json()["name"] == "Riverside Runners"


def test_get_unknown_club_returns_404(user_client: APIClient) -> None:
    response = user_client.get(reverse("clubs:club-detail", args=["no-such-club"]))

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_get_club_requires_auth(anonymous_client: APIClient, club: Club) -> None:
    assert anonymous_client.get(_detail_url(club)).status_code == 401


@pytest.mark.parametrize("role", [MembershipRole.OWNER, MembershipRole.ADMIN])
def test_owner_and_admin_can_update_club(club: Club, role: str) -> None:
    client = api_client_with_role(club, role)

    response = client.patch(_detail_url(club), {"name": "Renamed"}, format="json")

    assert response.status_code == 200
    club.refresh_from_db()
    assert club.name == "Renamed"


def test_update_club_ignores_slug(club: Club) -> None:
    client = api_client_with_role(club, MembershipRole.OWNER)

    client.patch(_detail_url(club), {"slug": "hijacked"}, format="json")

    club.refresh_from_db()
    assert club.slug == "riverside"


def test_update_club_rejects_blank_name(club: Club) -> None:
    client = api_client_with_role(club, MembershipRole.OWNER)

    response = client.patch(_detail_url(club), {"name": ""}, format="json")

    assert response.status_code == 400
    assert "name" in response.json()["error"]["details"]


def test_member_cannot_update_club(club: Club) -> None:
    client = api_client_with_role(club, MembershipRole.MEMBER)

    response = client.patch(_detail_url(club), {"name": "Renamed"}, format="json")

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"


def test_non_member_cannot_update_club(user_client: APIClient, club: Club) -> None:
    response = user_client.patch(_detail_url(club), {"name": "Renamed"}, format="json")

    assert response.status_code == 403


def test_update_club_requires_auth(anonymous_client: APIClient, club: Club) -> None:
    response = anonymous_client.patch(_detail_url(club), {"name": "Renamed"}, format="json")

    assert response.status_code == 401


# Members


def test_admin_lists_members_without_n_plus_one(
    club: Club, django_assert_num_queries: AssertNumQueries
) -> None:
    client = api_client_with_role(club, MembershipRole.ADMIN)
    ClubMembershipFactory.create_batch(3, club=club)

    # User from the JWT, club, role check, count, page of members with users joined.
    with django_assert_num_queries(5):
        response = client.get(reverse("clubs:member-list", args=[club.slug]))

    assert response.status_code == 200
    assert response.json()["count"] == 4


def test_member_cannot_list_members(club: Club) -> None:
    client = api_client_with_role(club, MembershipRole.MEMBER)

    assert client.get(reverse("clubs:member-list", args=[club.slug])).status_code == 403


def test_list_members_requires_auth(anonymous_client: APIClient, club: Club) -> None:
    response = anonymous_client.get(reverse("clubs:member-list", args=[club.slug]))

    assert response.status_code == 401


# Role change


def test_owner_changes_member_role(club: Club) -> None:
    client = api_client_with_role(club, MembershipRole.OWNER)
    member = ClubMembershipFactory.create(club=club, role=MembershipRole.MEMBER)

    response = client.patch(
        reverse("clubs:member-role", args=[club.slug, member.pk]),
        {"role": MembershipRole.ADMIN},
        format="json",
    )

    assert response.status_code == 200
    assert response.json()["role"] == MembershipRole.ADMIN


def test_role_cannot_be_set_to_owner(club: Club) -> None:
    client = api_client_with_role(club, MembershipRole.OWNER)
    member = ClubMembershipFactory.create(club=club)

    response = client.patch(
        reverse("clubs:member-role", args=[club.slug, member.pk]),
        {"role": MembershipRole.OWNER},
        format="json",
    )

    assert response.status_code == 400
    assert "role" in response.json()["error"]["details"]


def test_owner_role_cannot_be_changed(club: Club) -> None:
    owner = ClubMembershipFactory.create(club=club, role=MembershipRole.OWNER)

    response = api_client_for(owner.user).patch(
        reverse("clubs:member-role", args=[club.slug, owner.pk]),
        {"role": MembershipRole.MEMBER},
        format="json",
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "owner_role_change"


def test_admin_cannot_change_roles(club: Club) -> None:
    client = api_client_with_role(club, MembershipRole.ADMIN)
    member = ClubMembershipFactory.create(club=club)

    response = client.patch(
        reverse("clubs:member-role", args=[club.slug, member.pk]),
        {"role": MembershipRole.ADMIN},
        format="json",
    )

    assert response.status_code == 403


def test_role_change_for_membership_of_other_club_returns_404(club: Club) -> None:
    client = api_client_with_role(club, MembershipRole.OWNER)
    other_membership = ClubMembershipFactory.create()

    response = client.patch(
        reverse("clubs:member-role", args=[club.slug, other_membership.pk]),
        {"role": MembershipRole.ADMIN},
        format="json",
    )

    assert response.status_code == 404


def test_role_change_requires_auth(anonymous_client: APIClient, club: Club) -> None:
    member = ClubMembershipFactory.create(club=club)

    response = anonymous_client.patch(
        reverse("clubs:member-role", args=[club.slug, member.pk]),
        {"role": MembershipRole.ADMIN},
        format="json",
    )

    assert response.status_code == 401


# Ownership transfer


def test_owner_transfers_ownership(club: Club) -> None:
    owner = ClubMembershipFactory.create(club=club, role=MembershipRole.OWNER)
    member = ClubMembershipFactory.create(club=club, role=MembershipRole.MEMBER)

    response = api_client_for(owner.user).post(
        reverse("clubs:transfer-ownership", args=[club.slug]),
        {"user_id": member.user_id},
        format="json",
    )

    assert response.status_code == 200
    assert get_role(user=member.user, club=club) == MembershipRole.OWNER
    assert get_role(user=owner.user, club=club) == MembershipRole.ADMIN


def test_transfer_to_non_member_returns_400(club: Club) -> None:
    client = api_client_with_role(club, MembershipRole.OWNER)

    response = client.post(
        reverse("clubs:transfer-ownership", args=[club.slug]),
        {"user_id": UserFactory.create().pk},
        format="json",
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "not_a_member"


def test_transfer_requires_user_id(club: Club) -> None:
    client = api_client_with_role(club, MembershipRole.OWNER)

    response = client.post(reverse("clubs:transfer-ownership", args=[club.slug]), {}, format="json")

    assert response.status_code == 400
    assert "user_id" in response.json()["error"]["details"]


def test_admin_cannot_transfer_ownership(club: Club) -> None:
    ClubMembershipFactory.create(club=club, role=MembershipRole.OWNER)
    admin_membership = ClubMembershipFactory.create(club=club, role=MembershipRole.ADMIN)

    response = api_client_for(admin_membership.user).post(
        reverse("clubs:transfer-ownership", args=[club.slug]),
        {"user_id": admin_membership.user_id},
        format="json",
    )

    assert response.status_code == 403


def test_transfer_requires_auth(anonymous_client: APIClient, club: Club) -> None:
    response = anonymous_client.post(
        reverse("clubs:transfer-ownership", args=[club.slug]), {"user_id": 1}, format="json"
    )

    assert response.status_code == 401
