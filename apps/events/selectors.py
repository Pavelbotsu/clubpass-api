from django.db.models import QuerySet
from django.utils import timezone

from apps.clubs.models import Club

from .models import Event, Registration


def event_list(*, club: Club, kind: str | None = None, upcoming: bool = False) -> QuerySet[Event]:
    events = club.events.order_by("starts_at", "id")
    if kind:
        events = events.filter(kind=kind)
    if upcoming:
        events = events.filter(starts_at__gte=timezone.now())
    return events


def event_registrations(*, event: Event) -> QuerySet[Registration]:
    return event.registrations.select_related("user").order_by("registered_at", "id")
