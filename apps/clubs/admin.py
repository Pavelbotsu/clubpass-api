from typing import TypedDict

from django.contrib import admin
from django.db.models import Count, QuerySet
from django.http import HttpRequest
from django_stubs_ext import WithAnnotations

from .models import Club, ClubMembership, MembershipRole
from .services import change_member_role


class MemberCount(TypedDict):
    member_count: int


class ClubMembershipInline(admin.TabularInline[ClubMembership, Club]):
    model = ClubMembership
    extra = 0
    autocomplete_fields = ("user",)


@admin.register(Club)
class ClubAdmin(admin.ModelAdmin[Club]):
    list_display = ("name", "slug", "member_count", "created_at")
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}  # noqa: RUF012 (Django reads it as a class attribute)
    inlines = (ClubMembershipInline,)

    def get_queryset(self, request: HttpRequest) -> QuerySet[Club]:
        # Count members in the list query itself instead of one extra query per club.
        return super().get_queryset(request).annotate(member_count=Count("memberships"))

    @admin.display(description="Members", ordering="member_count")
    # Quoted: WithAnnotations with two arguments is understood by mypy only, not at runtime.
    def member_count(self, obj: "WithAnnotations[Club, MemberCount]") -> int:
        return obj.member_count


@admin.register(ClubMembership)
class ClubMembershipAdmin(admin.ModelAdmin[ClubMembership]):
    list_display = ("user", "club", "role", "joined_at")
    list_filter = ("role", "club")
    search_fields = ("user__email", "club__name")
    list_select_related = ("user", "club")
    autocomplete_fields = ("user", "club")
    actions = ("promote_to_admin", "demote_to_member")

    @admin.action(description="Promote selected members to admin")
    def promote_to_admin(self, request: HttpRequest, queryset: QuerySet[ClubMembership]) -> None:
        self._change_roles(request, queryset, MembershipRole.ADMIN)

    @admin.action(description="Demote selected admins to member")
    def demote_to_member(self, request: HttpRequest, queryset: QuerySet[ClubMembership]) -> None:
        self._change_roles(request, queryset, MembershipRole.MEMBER)

    def _change_roles(
        self, request: HttpRequest, queryset: QuerySet[ClubMembership], role: str
    ) -> None:
        # Owners are skipped: changing the owner is an ownership transfer, not a role change.
        memberships = list(queryset.exclude(role=MembershipRole.OWNER))
        for membership in memberships:
            change_member_role(membership=membership, role=role)
        self.message_user(request, f"{len(memberships)} membership(s) changed to {role}.")
