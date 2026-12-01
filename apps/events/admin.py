from typing import TypedDict

from django.contrib import admin
from django.db.models import Count, QuerySet
from django.http import HttpRequest
from django_stubs_ext import WithAnnotations

from .models import Event, Registration, Result


class RegistrationCount(TypedDict):
    registration_count: int


@admin.register(Event)
class EventAdmin(admin.ModelAdmin[Event]):
    list_display = ("title", "club", "kind", "starts_at", "is_paid", "registration_count")
    list_filter = ("kind", "is_paid", "club")
    search_fields = ("title", "club__name")
    date_hierarchy = "starts_at"
    list_select_related = ("club",)
    autocomplete_fields = ("club",)

    def get_queryset(self, request: HttpRequest) -> QuerySet[Event]:
        # Count registrations in the list query itself instead of one extra query per event.
        return super().get_queryset(request).annotate(registration_count=Count("registrations"))

    # Quoted: WithAnnotations with two arguments is understood by mypy only, not at runtime.
    @admin.display(description="Registrations", ordering="registration_count")
    def registration_count(self, obj: "WithAnnotations[Event, RegistrationCount]") -> int:
        return obj.registration_count


@admin.register(Registration)
class RegistrationAdmin(admin.ModelAdmin[Registration]):
    list_display = ("user", "event", "category", "registered_at")
    list_filter = ("event__club", "category")
    search_fields = ("user__email", "event__title")
    list_select_related = ("user", "event")
    autocomplete_fields = ("user", "event")


@admin.register(Result)
class ResultAdmin(admin.ModelAdmin[Result]):
    list_display = ("participant", "event", "category", "time")
    list_filter = ("registration__event__club",)
    search_fields = ("registration__user__email", "registration__event__title")
    list_select_related = ("registration__user", "registration__event")
    autocomplete_fields = ("registration",)

    @admin.display(description="Participant", ordering="registration__user__email")
    def participant(self, obj: Result) -> str:
        return obj.registration.user.email

    @admin.display(description="Event", ordering="registration__event__starts_at")
    def event(self, obj: Result) -> Event:
        return obj.registration.event

    @admin.display(description="Category", ordering="registration__category")
    def category(self, obj: Result) -> str:
        return obj.registration.category

    @admin.display(description="Time", ordering="time_ms")
    def time(self, obj: Result) -> str:
        return obj.formatted_time
