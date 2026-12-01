from django.db.models import QuerySet

from apps.accounts.models import User

from .models import Club, ClubMembership


def club_list() -> QuerySet[Club]:
    return Club.objects.order_by("name")


def club_members(*, club: Club) -> QuerySet[ClubMembership]:
    return club.memberships.select_related("user").order_by("joined_at", "id")


def get_role(*, user: User, club: Club) -> str | None:
    """The user's role in the club, or None if they are not a member."""
    return (
        ClubMembership.objects.filter(user=user, club=club).values_list("role", flat=True).first()
    )
