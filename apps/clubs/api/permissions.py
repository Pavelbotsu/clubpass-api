from typing import Any, cast

from django.shortcuts import get_object_or_404
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.clubs.models import Club, MembershipRole
from apps.clubs.selectors import get_role


class ClubScopedMixin:
    """For views under /clubs/<club_slug>/: loads the club once per request."""

    kwargs: dict[str, Any]
    _club: Club | None = None

    def get_club(self) -> Club:
        if self._club is None:
            self._club = get_object_or_404(Club, slug=self.kwargs["club_slug"])
        return self._club


class ClubRolePermission(BasePermission):
    allowed_roles: tuple[str, ...] = ()

    def has_permission(self, request: Request, view: APIView) -> bool:
        if not isinstance(view, ClubScopedMixin):
            raise TypeError(f"{type(self).__name__} needs a view with ClubScopedMixin.")
        # Listed after IsAuthenticated, so the user is real here. An unknown club gives 404.
        role = get_role(user=cast(User, request.user), club=view.get_club())
        return role in self.allowed_roles


class IsClubOwner(ClubRolePermission):
    allowed_roles = (MembershipRole.OWNER,)


class IsClubAdminOrOwner(ClubRolePermission):
    allowed_roles = (MembershipRole.OWNER, MembershipRole.ADMIN)
