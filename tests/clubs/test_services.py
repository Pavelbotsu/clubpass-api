import pytest
from django.core.exceptions import ValidationError

from apps.clubs.models import MembershipRole
from apps.clubs.selectors import get_role
from apps.clubs.services import (
    change_member_role,
    create_club,
    transfer_ownership,
    update_club,
)
from tests.factories import ClubFactory, ClubMembershipFactory, UserFactory

pytestmark = pytest.mark.django_db


def test_create_club_makes_creator_owner() -> None:
    user = UserFactory.create()

    club = create_club(owner=user, name="Riverside Runners", slug="riverside")

    assert get_role(user=user, club=club) == MembershipRole.OWNER


def test_update_club_changes_only_given_fields() -> None:
    club = ClubFactory.create(name="Old name", description="Keep me")

    update_club(club=club, name="New name")

    club.refresh_from_db()
    assert club.name == "New name"
    assert club.description == "Keep me"


def test_change_member_role() -> None:
    membership = ClubMembershipFactory.create(role=MembershipRole.MEMBER)

    change_member_role(membership=membership, role=MembershipRole.ADMIN)

    membership.refresh_from_db()
    assert membership.role == MembershipRole.ADMIN


def test_change_member_role_cannot_touch_the_owner() -> None:
    owner = ClubMembershipFactory.create(role=MembershipRole.OWNER)

    with pytest.raises(ValidationError) as error:
        change_member_role(membership=owner, role=MembershipRole.MEMBER)

    assert error.value.code == "owner_role_change"


def test_change_member_role_cannot_make_an_owner() -> None:
    member = ClubMembershipFactory.create(role=MembershipRole.MEMBER)

    with pytest.raises(ValidationError) as error:
        change_member_role(membership=member, role=MembershipRole.OWNER)

    assert error.value.code == "owner_role_change"


def test_transfer_ownership_swaps_roles() -> None:
    club = ClubFactory.create()
    old_owner = ClubMembershipFactory.create(club=club, role=MembershipRole.OWNER)
    member = ClubMembershipFactory.create(club=club, role=MembershipRole.MEMBER)

    transfer_ownership(club=club, new_owner_id=member.user_id)

    assert get_role(user=member.user, club=club) == MembershipRole.OWNER
    assert get_role(user=old_owner.user, club=club) == MembershipRole.ADMIN


def test_transfer_ownership_to_non_member_fails() -> None:
    club = ClubFactory.create()
    ClubMembershipFactory.create(club=club, role=MembershipRole.OWNER)
    outsider = UserFactory.create()

    with pytest.raises(ValidationError) as error:
        transfer_ownership(club=club, new_owner_id=outsider.pk)

    assert error.value.code == "not_a_member"


def test_transfer_ownership_to_current_owner_fails() -> None:
    owner = ClubMembershipFactory.create(role=MembershipRole.OWNER)

    with pytest.raises(ValidationError) as error:
        transfer_ownership(club=owner.club, new_owner_id=owner.user_id)

    assert error.value.code == "already_owner"


def test_get_role_returns_none_for_non_member() -> None:
    assert get_role(user=UserFactory.create(), club=ClubFactory.create()) is None
