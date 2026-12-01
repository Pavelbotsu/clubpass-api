from typing import cast

from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.clubs import selectors, services
from apps.clubs.models import Club, ClubMembership

from .permissions import ClubScopedMixin, IsClubAdminOrOwner, IsClubOwner
from .serializers import (
    ClubMemberSerializer,
    ClubSerializer,
    ClubUpdateSerializer,
    MemberRoleSerializer,
    TransferOwnershipSerializer,
)


class ClubListCreateView(generics.ListAPIView[Club]):
    serializer_class = ClubSerializer

    def get_queryset(self) -> QuerySet[Club]:
        return selectors.club_list()

    @extend_schema(request=ClubSerializer, responses={201: ClubSerializer})
    def post(self, request: Request) -> Response:
        serializer = ClubSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        club = services.create_club(owner=cast(User, request.user), **serializer.validated_data)
        return Response(ClubSerializer(club).data, status=status.HTTP_201_CREATED)


class ClubDetailView(ClubScopedMixin, APIView):
    def get_permissions(self) -> list[BasePermission]:
        if self.request.method == "PATCH":
            return [IsAuthenticated(), IsClubAdminOrOwner()]
        return [IsAuthenticated()]

    @extend_schema(responses=ClubSerializer)
    def get(self, request: Request, club_slug: str) -> Response:
        return Response(ClubSerializer(self.get_club()).data)

    @extend_schema(request=ClubUpdateSerializer, responses=ClubSerializer)
    def patch(self, request: Request, club_slug: str) -> Response:
        serializer = ClubUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        club = services.update_club(club=self.get_club(), **serializer.validated_data)
        return Response(ClubSerializer(club).data)


class ClubMemberListView(ClubScopedMixin, generics.ListAPIView[ClubMembership]):
    serializer_class = ClubMemberSerializer
    permission_classes = (IsAuthenticated, IsClubAdminOrOwner)

    def get_queryset(self) -> QuerySet[ClubMembership]:
        return selectors.club_members(club=self.get_club())


class ClubMemberRoleView(ClubScopedMixin, APIView):
    permission_classes = (IsAuthenticated, IsClubOwner)

    @extend_schema(request=MemberRoleSerializer, responses=ClubMemberSerializer)
    def patch(self, request: Request, club_slug: str, membership_id: int) -> Response:
        membership = get_object_or_404(
            selectors.club_members(club=self.get_club()), pk=membership_id
        )
        serializer = MemberRoleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        membership = services.change_member_role(
            membership=membership, role=serializer.validated_data["role"]
        )
        return Response(ClubMemberSerializer(membership).data)


class TransferOwnershipView(ClubScopedMixin, APIView):
    permission_classes = (IsAuthenticated, IsClubOwner)

    @extend_schema(request=TransferOwnershipSerializer, responses=ClubMemberSerializer)
    def post(self, request: Request, club_slug: str) -> Response:
        serializer = TransferOwnershipSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        new_owner = services.transfer_ownership(
            club=self.get_club(), new_owner_id=serializer.validated_data["user_id"]
        )
        return Response(ClubMemberSerializer(new_owner).data)
