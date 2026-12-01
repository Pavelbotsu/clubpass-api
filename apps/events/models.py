from django.conf import settings
from django.db import models

from apps.clubs.models import Club


class EventKind(models.TextChoices):
    RACE = "race", "Race"
    TRAINING = "training", "Training"


class Event(models.Model):
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="events")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    kind = models.CharField(max_length=10, choices=EventKind.choices)
    starts_at = models.DateTimeField()
    location = models.CharField(max_length=200, blank=True)
    # "Paid" means subscribers only; events have no price of their own.
    is_paid = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("starts_at",)
        constraints = (
            models.CheckConstraint(
                condition=models.Q(kind__in=EventKind.values), name="events_event_kind_valid"
            ),
        )
        indexes = (
            # The main list query: a club's events ordered by start time.
            models.Index(fields=("club", "starts_at"), name="events_event_club_start_idx"),
        )

    def __str__(self) -> str:
        return f"{self.title} ({self.starts_at:%Y-%m-%d})"


class Registration(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="registrations")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="registrations"
    )
    # Free text such as "M40" or "Women open"; the leaderboard ranks within each category.
    category = models.CharField(max_length=50, blank=True)
    registered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("registered_at",)
        constraints = (
            # Its index (event_id, user_id) also serves "all registrations of an event".
            models.UniqueConstraint(
                fields=("event", "user"), name="events_registration_unique_event_user"
            ),
        )

    def __str__(self) -> str:
        return f"{self.user} -> {self.event}"


class Result(models.Model):
    # One-to-one with Registration: only registered people can have a result, at most one,
    # and the category is not stored twice.
    registration = models.OneToOneField(
        Registration, on_delete=models.CASCADE, related_name="result"
    )
    # Integer milliseconds, for the same reason as money in cents: exact and easy to compare.
    time_ms = models.PositiveIntegerField()
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("time_ms",)
        constraints = (
            models.CheckConstraint(
                condition=models.Q(time_ms__gt=0), name="events_result_time_positive"
            ),
        )

    def __str__(self) -> str:
        return f"{self.registration}: {self.formatted_time}"

    @property
    def formatted_time(self) -> str:
        hours, rest = divmod(self.time_ms, 3_600_000)
        minutes, rest = divmod(rest, 60_000)
        seconds, milliseconds = divmod(rest, 1000)
        return f"{hours}:{minutes:02d}:{seconds:02d}.{milliseconds:03d}"
