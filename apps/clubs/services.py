from django.core.exceptions import ValidationError
from django.db import transaction

from apps.accounts.models import User

from .models import Club, ClubMembership, MembershipRole


@transaction.atomic
def create_club(*, owner: User, name: str, slug: str, description: str = "") -> Club:
    # Club and owner membership are created together: a club without an owner must not exist.
    club = Club.objects.create(name=name, slug=slug, description=description)
    ClubMembership.objects.create(user=owner, club=club, role=MembershipRole.OWNER)
    return club


def update_club(*, club: Club, name: str | None = None, description: str | None = None) -> Club:
    # The slug is deliberately not editable: it is the club's URL.
    if name is not None:
        club.name = name
    if description is not None:
        club.description = description
    club.save(update_fields=["name", "description", "updated_at"])
    return club


def change_member_role(*, membership: ClubMembership, role: str) -> ClubMembership:
    if membership.role == MembershipRole.OWNER or role == MembershipRole.OWNER:
        raise ValidationError(
            "The owner changes only through an ownership transfer.", code="owner_role_change"
        )
    membership.role = role
    membership.save(update_fields=["role"])
    return membership


@transaction.atomic
def transfer_ownership(*, club: Club, new_owner_id: int) -> ClubMembership:
    # Lock both rows so two transfers running at the same time cannot interleave.
    current_owner = ClubMembership.objects.select_for_update().get(
        club=club, role=MembershipRole.OWNER
    )
    new_owner = (
        ClubMembership.objects.select_for_update().filter(club=club, user_id=new_owner_id).first()
    )
    if new_owner is None:
        raise ValidationError("The new owner must be a member of the club.", code="not_a_member")
    if new_owner.pk == current_owner.pk:
        raise ValidationError("This user already owns the club.", code="already_owner")

    # Demote first: the partial unique index never allows two owners, not even for a moment.
    current_owner.role = MembershipRole.ADMIN
    current_owner.save(update_fields=["role"])
    new_owner.role = MembershipRole.OWNER
    new_owner.save(update_fields=["role"])
    return new_owner


def add_member(*, user: User, club: Club) -> None:
    """Give a subscriber the member role. Owners and admins keep their higher role."""
    ClubMembership.objects.get_or_create(
        user=user, club=club, defaults={"role": MembershipRole.MEMBER}
    )


def remove_member(*, user: User, club: Club) -> None:
    """Take the member role away when a subscription ends. Owners and admins are untouched."""
    ClubMembership.objects.filter(user=user, club=club, role=MembershipRole.MEMBER).delete()
