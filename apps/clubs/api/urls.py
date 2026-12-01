from django.urls import path

from .views import (
    ClubDetailView,
    ClubListCreateView,
    ClubMemberListView,
    ClubMemberRoleView,
    TransferOwnershipView,
)

app_name = "clubs"

urlpatterns = [
    path("", ClubListCreateView.as_view(), name="club-list"),
    path("<slug:club_slug>/", ClubDetailView.as_view(), name="club-detail"),
    path("<slug:club_slug>/members/", ClubMemberListView.as_view(), name="member-list"),
    path(
        "<slug:club_slug>/members/<int:membership_id>/",
        ClubMemberRoleView.as_view(),
        name="member-role",
    ),
    path(
        "<slug:club_slug>/transfer-ownership/",
        TransferOwnershipView.as_view(),
        name="transfer-ownership",
    ),
]
