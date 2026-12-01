from datetime import datetime

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.billing.selectors import has_active_subscription
from apps.clubs.models import Club, MembershipRole
from apps.clubs.selectors import get_role

from .models import Event, Registration


def create_event(
    *,
    club: Club,
    title: str,
    kind: str,
    starts_at: datetime,
    description: str = "",
    location: str = "",
    is_paid: bool = False,
) -> Event:
    return Event.objects.create(
        club=club,
        title=title,
        kind=kind,
        starts_at=starts_at,
        description=description,
        location=location,
        is_paid=is_paid,
    )


def update_event(
    *,
    event: Event,
    title: str | None = None,
    kind: str | None = None,
    starts_at: datetime | None = None,
    description: str | None = None,
    location: str | None = None,
    is_paid: bool | None = None,
) -> Event:
    if title is not None:
        event.title = title
    if kind is not None:
        event.kind = kind
    if starts_at is not None:
        event.starts_at = starts_at
    if description is not None:
        event.description = description
    if location is not None:
        event.location = location
    if is_paid is not None:
        event.is_paid = is_paid
    event.save()
    return event


def _ensure_not_started(event: Event) -> None:
    if event.starts_at <= timezone.now():
        raise ValidationError("The event has already started.", code="event_started")


def _can_attend_paid_event(*, user: User, club: Club) -> bool:
    # Owners and admins run the club, so they do not need a subscription.
    if get_role(user=user, club=club) in (MembershipRole.OWNER, MembershipRole.ADMIN):
        return True
    return has_active_subscription(user=user, club=club)


def register_for_event(*, user: User, event: Event, category: str = "") -> Registration:
    _ensure_not_started(event)
    if event.is_paid and not _can_attend_paid_event(user=user, club=event.club):
        raise ValidationError(
            "This event is for members with an active subscription.",
            code="subscription_required",
        )
    try:
        # Savepoint: the unique (event, user) constraint catches double submissions.
        with transaction.atomic():
            return Registration.objects.create(user=user, event=event, category=category)
    except IntegrityError as error:
        raise ValidationError(
            "You are already registered for this event.", code="already_registered"
        ) from error


def cancel_registration(*, user: User, event: Event) -> None:
    _ensure_not_started(event)
    deleted_count, _ = Registration.objects.filter(user=user, event=event).delete()
    if deleted_count == 0:
        raise ValidationError("You are not registered for this event.", code="not_registered")
