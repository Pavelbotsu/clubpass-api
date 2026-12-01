from collections.abc import Callable
from contextlib import AbstractContextManager

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.billing.models import MembershipPlan
from apps.clubs.models import Club, MembershipRole
from tests.factories import ClubFactory, MembershipPlanFactory
from tests.helpers import api_client_with_role

pytestmark = pytest.mark.django_db

AssertNumQueries = Callable[[int], AbstractContextManager[object]]

NEW_PLAN = {"name": "Standard", "price_cents": 2500, "currency": "eur", "interval": "month"}


@pytest.fixture
def club() -> Club:
    return ClubFactory.create(slug="riverside")


def _list_url(club: Club) -> str:
    return reverse("billing:plan-list", args=[club.slug])


def _detail_url(plan: MembershipPlan) -> str:
    return reverse("billing:plan-detail", args=[plan.club.slug, plan.pk])


# List


def test_list_active_plans_without_n_plus_one(
    user_client: APIClient, club: Club, django_assert_num_queries: AssertNumQueries
) -> None:
    MembershipPlanFactory.create_batch(3, club=club)
    MembershipPlanFactory.create(club=club, is_active=False)

    # User from the JWT, club, count, page of plans.
    with django_assert_num_queries(4):
        response = user_client.get(_list_url(club))

    assert response.status_code == 200
    assert response.json()["count"] == 3


def test_list_plans_of_unknown_club_returns_404(user_client: APIClient) -> None:
    response = user_client.get(reverse("billing:plan-list", args=["no-such-club"]))

    assert response.status_code == 404


def test_list_plans_requires_auth(anonymous_client: APIClient, club: Club) -> None:
    assert anonymous_client.get(_list_url(club)).status_code == 401


# Create


@pytest.mark.parametrize("role", [MembershipRole.OWNER, MembershipRole.ADMIN])
def test_owner_and_admin_create_plan(club: Club, role: str) -> None:
    response = api_client_with_role(club, role).post(_list_url(club), NEW_PLAN, format="json")

    assert response.status_code == 201
    assert response.json()["price_display"] == "25.00 EUR"
    assert club.plans.filter(name="Standard").exists()


def test_member_cannot_create_plan(club: Club) -> None:
    client = api_client_with_role(club, MembershipRole.MEMBER)

    assert client.post(_list_url(club), NEW_PLAN, format="json").status_code == 403


def test_non_member_cannot_create_plan(user_client: APIClient, club: Club) -> None:
    assert user_client.post(_list_url(club), NEW_PLAN, format="json").status_code == 403


def test_create_plan_requires_auth(anonymous_client: APIClient, club: Club) -> None:
    assert anonymous_client.post(_list_url(club), NEW_PLAN, format="json").status_code == 401


@pytest.mark.parametrize(
    ("field", "value"),
    [("price_cents", 0), ("currency", "usd"), ("interval", "week"), ("name", "")],
)
def test_create_plan_validates_fields(club: Club, field: str, value: object) -> None:
    client = api_client_with_role(club, MembershipRole.OWNER)

    response = client.post(_list_url(club), {**NEW_PLAN, field: value}, format="json")

    assert response.status_code == 400
    assert field in response.json()["error"]["details"]


def test_create_plan_with_taken_name_returns_400(club: Club) -> None:
    MembershipPlanFactory.create(club=club, name="Standard")
    client = api_client_with_role(club, MembershipRole.OWNER)

    response = client.post(_list_url(club), NEW_PLAN, format="json")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "plan_name_taken"


# Update


def test_admin_archives_plan(club: Club) -> None:
    plan = MembershipPlanFactory.create(club=club)
    client = api_client_with_role(club, MembershipRole.ADMIN)

    response = client.patch(_detail_url(plan), {"is_active": False}, format="json")

    assert response.status_code == 200
    plan.refresh_from_db()
    assert plan.is_active is False


def test_update_plan_ignores_price(club: Club) -> None:
    plan = MembershipPlanFactory.create(club=club, price_cents=2500)
    client = api_client_with_role(club, MembershipRole.OWNER)

    client.patch(_detail_url(plan), {"price_cents": 1}, format="json")

    plan.refresh_from_db()
    assert plan.price_cents == 2500


def test_update_plan_with_taken_name_returns_400(club: Club) -> None:
    plan = MembershipPlanFactory.create(club=club, name="Basic")
    MembershipPlanFactory.create(club=club, name="Premium")
    client = api_client_with_role(club, MembershipRole.OWNER)

    response = client.patch(_detail_url(plan), {"name": "Premium"}, format="json")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "plan_name_taken"


def test_member_cannot_update_plan(club: Club) -> None:
    plan = MembershipPlanFactory.create(club=club)
    client = api_client_with_role(club, MembershipRole.MEMBER)

    assert client.patch(_detail_url(plan), {"name": "X"}, format="json").status_code == 403


def test_update_plan_of_other_club_returns_404(club: Club) -> None:
    other_plan = MembershipPlanFactory.create()
    client = api_client_with_role(club, MembershipRole.OWNER)

    response = client.patch(
        reverse("billing:plan-detail", args=[club.slug, other_plan.pk]),
        {"name": "Hijacked"},
        format="json",
    )

    assert response.status_code == 404


def test_update_plan_requires_auth(anonymous_client: APIClient, club: Club) -> None:
    plan = MembershipPlanFactory.create(club=club)

    assert anonymous_client.patch(_detail_url(plan), {}, format="json").status_code == 401
