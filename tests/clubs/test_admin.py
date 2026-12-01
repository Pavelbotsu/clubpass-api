import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.clubs.models import MembershipRole
from tests.factories import ClubMembershipFactory

pytestmark = pytest.mark.django_db


def _count_queries(client: Client, url: str) -> int:
    with CaptureQueriesContext(connection) as context:
        response = client.get(url)
    assert response.status_code == 200
    return len(context.captured_queries)


@pytest.mark.parametrize("model_name", ["club", "clubmembership"])
def test_changelist_loads(admin_client: Client, model_name: str) -> None:
    ClubMembershipFactory.create()

    response = admin_client.get(reverse(f"admin:clubs_{model_name}_changelist"))

    assert response.status_code == 200


@pytest.mark.parametrize("model_name", ["club", "clubmembership"])
def test_changelist_query_count_does_not_grow_with_rows(
    admin_client: Client, model_name: str
) -> None:
    url = reverse(f"admin:clubs_{model_name}_changelist")
    ClubMembershipFactory.create()
    _count_queries(admin_client, url)  # warm-up: first request fills per-process caches
    queries_with_one_row = _count_queries(admin_client, url)

    ClubMembershipFactory.create_batch(3)

    assert _count_queries(admin_client, url) == queries_with_one_row


def test_promote_to_admin_action_skips_owners(admin_client: Client) -> None:
    owner = ClubMembershipFactory.create(role=MembershipRole.OWNER)
    member = ClubMembershipFactory.create(role=MembershipRole.MEMBER)

    response = admin_client.post(
        reverse("admin:clubs_clubmembership_changelist"),
        {"action": "promote_to_admin", "_selected_action": [owner.pk, member.pk]},
    )

    assert response.status_code == 302
    owner.refresh_from_db()
    member.refresh_from_db()
    assert owner.role == MembershipRole.OWNER
    assert member.role == MembershipRole.ADMIN


def test_demote_to_member_action_skips_owners(admin_client: Client) -> None:
    owner = ClubMembershipFactory.create(role=MembershipRole.OWNER)
    admin_membership = ClubMembershipFactory.create(role=MembershipRole.ADMIN)

    response = admin_client.post(
        reverse("admin:clubs_clubmembership_changelist"),
        {"action": "demote_to_member", "_selected_action": [owner.pk, admin_membership.pk]},
    )

    assert response.status_code == 302
    owner.refresh_from_db()
    admin_membership.refresh_from_db()
    assert owner.role == MembershipRole.OWNER
    assert admin_membership.role == MembershipRole.MEMBER
