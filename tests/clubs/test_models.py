import pytest
from django.db import IntegrityError, transaction

from apps.clubs.models import ClubMembership, MembershipRole
from tests.factories import ClubFactory, ClubMembershipFactory, UserFactory

pytestmark = pytest.mark.django_db


def test_club_str_returns_name() -> None:
    club = ClubFactory.create(name="Riverside Runners")

    assert str(club) == "Riverside Runners"


def test_club_slug_is_unique() -> None:
    ClubFactory.create(slug="riverside")

    with pytest.raises(IntegrityError), transaction.atomic():
        ClubFactory.create(slug="riverside")


def test_user_can_belong_to_several_clubs() -> None:
    user = UserFactory.create()

    ClubMembershipFactory.create(user=user)
    ClubMembershipFactory.create(user=user)

    assert user.club_memberships.count() == 2


def test_user_cannot_join_same_club_twice() -> None:
    membership = ClubMembershipFactory.create()

    with pytest.raises(IntegrityError), transaction.atomic():
        ClubMembershipFactory.create(user=membership.user, club=membership.club)


def test_membership_role_defaults_to_member() -> None:
    membership = ClubMembership.objects.create(user=UserFactory.create(), club=ClubFactory.create())

    assert membership.role == MembershipRole.MEMBER


def test_invalid_membership_role_rejected_by_db() -> None:
    with pytest.raises(IntegrityError), transaction.atomic():
        ClubMembershipFactory.create(role="superstar")


def test_club_cannot_have_two_owners() -> None:
    club = ClubFactory.create()
    ClubMembershipFactory.create(club=club, role=MembershipRole.OWNER)

    with pytest.raises(IntegrityError), transaction.atomic():
        ClubMembershipFactory.create(club=club, role=MembershipRole.OWNER)


def test_club_can_have_several_admins() -> None:
    club = ClubFactory.create()

    ClubMembershipFactory.create(club=club, role=MembershipRole.ADMIN)
    ClubMembershipFactory.create(club=club, role=MembershipRole.ADMIN)

    assert club.memberships.filter(role=MembershipRole.ADMIN).count() == 2


def test_ownership_can_be_transferred_by_demoting_first() -> None:
    club = ClubFactory.create()
    old_owner = ClubMembershipFactory.create(club=club, role=MembershipRole.OWNER)
    new_owner = ClubMembershipFactory.create(club=club, role=MembershipRole.ADMIN)

    old_owner.role = MembershipRole.ADMIN
    old_owner.save()
    new_owner.role = MembershipRole.OWNER
    new_owner.save()

    assert club.memberships.get(role=MembershipRole.OWNER) == new_owner


def test_membership_str() -> None:
    membership = ClubMembershipFactory.create(
        user=UserFactory.create(email="ann@example.com"),
        club=ClubFactory.create(name="Riverside Runners"),
        role=MembershipRole.ADMIN,
    )

    assert str(membership) == "ann@example.com - Riverside Runners (admin)"
