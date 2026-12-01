from django.contrib import admin
from django.db.models import Model, QuerySet
from django.http import HttpRequest

from .models import MembershipPlan, Payment, StripeEvent, Subscription


class ReadOnlyAdminMixin:
    """Stripe is the source of truth: these rows change only through webhook handling."""

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Model | None = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Model | None = None) -> bool:
        return False


@admin.register(MembershipPlan)
class MembershipPlanAdmin(admin.ModelAdmin[MembershipPlan]):
    list_display = ("name", "club", "price_display", "interval", "is_active")
    list_filter = ("is_active", "interval", "currency")
    search_fields = ("name", "club__name")
    list_select_related = ("club",)
    autocomplete_fields = ("club",)
    actions = ("archive_plans", "activate_plans")

    @admin.action(description="Archive selected plans")
    def archive_plans(self, request: HttpRequest, queryset: QuerySet[MembershipPlan]) -> None:
        updated = queryset.update(is_active=False)
        self.message_user(request, f"{updated} plan(s) archived.")

    @admin.action(description="Activate selected plans")
    def activate_plans(self, request: HttpRequest, queryset: QuerySet[MembershipPlan]) -> None:
        updated = queryset.update(is_active=True)
        self.message_user(request, f"{updated} plan(s) activated.")


@admin.register(Subscription)
class SubscriptionAdmin(ReadOnlyAdminMixin, admin.ModelAdmin[Subscription]):
    list_display = ("user", "plan", "status", "current_period_end", "cancel_at_period_end")
    list_filter = ("status", "club")
    search_fields = ("user__email", "stripe_subscription_id")
    # plan__club, not just plan: the plan's __str__ prints its club.
    list_select_related = ("user", "plan__club")


@admin.register(Payment)
class PaymentAdmin(ReadOnlyAdminMixin, admin.ModelAdmin[Payment]):
    list_display = ("stripe_invoice_id", "user_email", "amount_display", "status", "paid_at")
    list_filter = ("status", "currency")
    search_fields = ("stripe_invoice_id", "subscription__user__email")
    list_select_related = ("subscription__user",)

    @admin.display(description="User", ordering="subscription__user__email")
    def user_email(self, obj: Payment) -> str:
        return obj.subscription.user.email


@admin.register(StripeEvent)
class StripeEventAdmin(ReadOnlyAdminMixin, admin.ModelAdmin[StripeEvent]):
    list_display = ("stripe_event_id", "event_type", "received_at", "processed_at")
    list_filter = ("event_type", ("processed_at", admin.EmptyFieldListFilter))
    search_fields = ("stripe_event_id", "event_type")
    date_hierarchy = "received_at"
