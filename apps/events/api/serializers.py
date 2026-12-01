from rest_framework import serializers

from apps.events.models import Event, EventKind, Registration


class EventSerializer(serializers.ModelSerializer[Event]):
    class Meta:
        model = Event
        fields = ("id", "title", "description", "kind", "starts_at", "location", "is_paid")
        read_only_fields = ("id",)


class EventFilterSerializer(serializers.Serializer[Event]):
    """Validates the query parameters of the event list."""

    kind = serializers.ChoiceField(choices=EventKind.choices, required=False)
    upcoming = serializers.BooleanField(default=False)


class RegistrationSerializer(serializers.ModelSerializer[Registration]):
    user_id = serializers.IntegerField(source="user.id", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)

    class Meta:
        model = Registration
        fields = ("id", "user_id", "email", "category", "registered_at")
        read_only_fields = fields


class RegistrationCreateSerializer(serializers.Serializer[Registration]):
    category = serializers.CharField(max_length=50, required=False, allow_blank=True, default="")
