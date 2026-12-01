from typing import Any, cast

from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import generics, status
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.clubs.api.permissions import ClubScopedMixin, IsClubAdminOrOwner
from apps.events import selectors, services
from apps.events.models import Event, Registration

from .serializers import (
    EventFilterSerializer,
    EventSerializer,
    RegistrationCreateSerializer,
    RegistrationSerializer,
)


class EventScopedMixin(ClubScopedMixin):
    """For views under /clubs/<club_slug>/events/<event_id>/: the event must belong to the club."""

    _event: Event | None = None

    def get_event(self) -> Event:
        if self._event is None:
            self._event = get_object_or_404(Event, pk=self.kwargs["event_id"], club=self.get_club())
        return self._event


def _admin_only_for_writes(request: Request) -> list[BasePermission]:
    if request.method in ("POST", "PATCH"):
        return [IsAuthenticated(), IsClubAdminOrOwner()]
    return [IsAuthenticated()]


@extend_schema_view(get=extend_schema(parameters=[EventFilterSerializer]))
class EventListCreateView(ClubScopedMixin, generics.ListAPIView[Event]):
    serializer_class = EventSerializer

    def get_permissions(self) -> list[BasePermission]:
        return _admin_only_for_writes(self.request)

    def get_queryset(self) -> QuerySet[Event]:
        filters = EventFilterSerializer(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        return selectors.event_list(club=self.get_club(), **filters.validated_data)

    @extend_schema(request=EventSerializer, responses={201: EventSerializer})
    def post(self, request: Request, club_slug: str) -> Response:
        serializer = EventSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        event = services.create_event(club=self.get_club(), **serializer.validated_data)
        return Response(EventSerializer(event).data, status=status.HTTP_201_CREATED)


class EventDetailView(EventScopedMixin, APIView):
    def get_permissions(self) -> list[BasePermission]:
        return _admin_only_for_writes(self.request)

    @extend_schema(responses=EventSerializer)
    def get(self, request: Request, **kwargs: Any) -> Response:
        return Response(EventSerializer(self.get_event()).data)

    @extend_schema(request=EventSerializer, responses=EventSerializer)
    def patch(self, request: Request, **kwargs: Any) -> Response:
        serializer = EventSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        event = services.update_event(event=self.get_event(), **serializer.validated_data)
        return Response(EventSerializer(event).data)


class EventRegistrationListView(EventScopedMixin, generics.ListAPIView[Registration]):
    serializer_class = RegistrationSerializer
    permission_classes = (IsAuthenticated, IsClubAdminOrOwner)

    def get_queryset(self) -> QuerySet[Registration]:
        return selectors.event_registrations(event=self.get_event())


class MyRegistrationView(EventScopedMixin, APIView):
    """The current user's own registration for an event."""

    @extend_schema(request=RegistrationCreateSerializer, responses={201: RegistrationSerializer})
    def post(self, request: Request, **kwargs: Any) -> Response:
        serializer = RegistrationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        registration = services.register_for_event(
            user=cast(User, request.user),
            event=self.get_event(),
            category=serializer.validated_data["category"],
        )
        return Response(RegistrationSerializer(registration).data, status=status.HTTP_201_CREATED)

    @extend_schema(responses={204: None})
    def delete(self, request: Request, **kwargs: Any) -> Response:
        services.cancel_registration(user=cast(User, request.user), event=self.get_event())
        return Response(status=status.HTTP_204_NO_CONTENT)
