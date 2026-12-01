from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.billing import selectors, services
from apps.billing.models import MembershipPlan
from apps.clubs.api.permissions import ClubScopedMixin, IsClubAdminOrOwner

from .serializers import PlanSerializer, PlanUpdateSerializer


class PlanListCreateView(ClubScopedMixin, generics.ListAPIView[MembershipPlan]):
    serializer_class = PlanSerializer

    def get_permissions(self) -> list[BasePermission]:
        if self.request.method == "POST":
            return [IsAuthenticated(), IsClubAdminOrOwner()]
        return [IsAuthenticated()]

    def get_queryset(self) -> QuerySet[MembershipPlan]:
        return selectors.active_plans(club=self.get_club())

    @extend_schema(request=PlanSerializer, responses={201: PlanSerializer})
    def post(self, request: Request, club_slug: str) -> Response:
        serializer = PlanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        plan = services.create_plan(club=self.get_club(), **serializer.validated_data)
        return Response(PlanSerializer(plan).data, status=status.HTTP_201_CREATED)


class PlanDetailView(ClubScopedMixin, APIView):
    permission_classes = (IsAuthenticated, IsClubAdminOrOwner)

    @extend_schema(request=PlanUpdateSerializer, responses=PlanSerializer)
    def patch(self, request: Request, club_slug: str, plan_id: int) -> Response:
        # Archived plans are included so they can be activated again.
        plan = get_object_or_404(MembershipPlan, pk=plan_id, club=self.get_club())
        serializer = PlanUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        plan = services.update_plan(plan=plan, **serializer.validated_data)
        return Response(PlanSerializer(plan).data)
