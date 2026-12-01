from rest_framework import serializers

from apps.billing.models import MembershipPlan


class PlanSerializer(serializers.ModelSerializer[MembershipPlan]):
    class Meta:
        model = MembershipPlan
        fields = (
            "id",
            "name",
            "description",
            "price_cents",
            "currency",
            "interval",
            "price_display",
            "is_active",
        )
        read_only_fields = ("id", "price_display", "is_active")
        # The database also checks this; validating here gives a field-level error message.
        extra_kwargs = {"price_cents": {"min_value": 1}}  # noqa: RUF012


class PlanUpdateSerializer(serializers.ModelSerializer[MembershipPlan]):
    # No price, currency or interval: they are fixed once the plan exists.
    class Meta:
        model = MembershipPlan
        fields = ("name", "description", "is_active")


class CheckoutSessionSerializer(serializers.Serializer[None]):
    checkout_url = serializers.URLField()
