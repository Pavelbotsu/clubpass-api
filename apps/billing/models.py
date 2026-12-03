from django.conf import settings
from django.db import models

from apps.clubs.models import Club


def format_cents(amount_cents: int, currency: str) -> str:
    # Integer division keeps money out of floats even for display: 1250 -> "12.50".
    return f"{amount_cents // 100}.{amount_cents % 100:02d} {currency.upper()}"


class Currency(models.TextChoices):
    EUR = "eur", "EUR"
    PLN = "pln", "PLN"


class BillingInterval(models.TextChoices):
    MONTH = "month", "Monthly"
    YEAR = "year", "Yearly"


class MembershipPlan(models.Model):
    club = models.ForeignKey(Club, on_delete=models.CASCADE, related_name="plans")
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    # Integer cents, like Stripe: floats cannot represent 0.10 exactly.
    price_cents = models.PositiveIntegerField()
    currency = models.CharField(max_length=3, choices=Currency.choices, default=Currency.EUR)
    interval = models.CharField(
        max_length=5, choices=BillingInterval.choices, default=BillingInterval.MONTH
    )
    # Empty until the plan is synced to a Stripe Price.
    stripe_price_id = models.CharField(max_length=255, blank=True)
    # Plans are archived, never deleted, because subscriptions keep pointing at them.
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("price_cents",)
        constraints = (
            models.CheckConstraint(
                condition=models.Q(price_cents__gt=0), name="billing_plan_price_positive"
            ),
            models.CheckConstraint(
                condition=models.Q(currency__in=Currency.values),
                name="billing_plan_currency_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(interval__in=BillingInterval.values),
                name="billing_plan_interval_valid",
            ),
            models.UniqueConstraint(
                fields=("club", "name"), name="billing_plan_unique_name_per_club"
            ),
            # Several plans may still lack a Stripe price; only real ids must be unique.
            models.UniqueConstraint(
                fields=("stripe_price_id",),
                condition=~models.Q(stripe_price_id=""),
                name="billing_plan_unique_stripe_price_id",
            ),
        )

    def __str__(self) -> str:
        return f"{self.club}: {self.name}"

    @property
    def price_display(self) -> str:
        return format_cents(self.price_cents, self.currency)


class SubscriptionStatus(models.TextChoices):
    INCOMPLETE = "incomplete", "Incomplete"
    ACTIVE = "active", "Active"
    PAST_DUE = "past_due", "Past due"
    CANCELED = "canceled", "Canceled"


# "Live" means the user still holds the subscription: at most one per user per club.
LIVE_SUBSCRIPTION_STATUSES = (SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE)


class Subscription(models.Model):
    # PROTECT everywhere: billing history must outlive users, plans and clubs.
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="subscriptions"
    )
    # Duplicates plan.club on purpose: the "one live subscription per user per club"
    # constraint below needs the club on this table, a unique index cannot follow a join.
    club = models.ForeignKey(Club, on_delete=models.PROTECT, related_name="subscriptions")
    plan = models.ForeignKey(MembershipPlan, on_delete=models.PROTECT, related_name="subscriptions")
    status = models.CharField(
        max_length=10, choices=SubscriptionStatus.choices, default=SubscriptionStatus.INCOMPLETE
    )
    stripe_subscription_id = models.CharField(max_length=255, unique=True)
    current_period_end = models.DateTimeField(null=True, blank=True)
    cancel_at_period_end = models.BooleanField(default=False)
    canceled_at = models.DateTimeField(null=True, blank=True)
    # The period the renewal reminder was sent for: a renewal moves current_period_end on,
    # which makes the next reminder due again without any reset.
    reminder_sent_for_period_end = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = (
            models.CheckConstraint(
                condition=models.Q(status__in=SubscriptionStatus.values),
                name="billing_subscription_status_valid",
            ),
            # Incomplete is left out so an abandoned checkout never blocks a new one.
            models.UniqueConstraint(
                fields=("user", "club"),
                condition=models.Q(status__in=LIVE_SUBSCRIPTION_STATUSES),
                name="billing_subscription_one_live_per_user_club",
            ),
        )
        indexes = (
            # Serves the nightly job and renewal reminders: "status = X and period ends before T".
            models.Index(
                fields=("status", "current_period_end"), name="billing_sub_status_period_idx"
            ),
        )

    def __str__(self) -> str:
        return f"{self.user} - {self.plan} ({self.status})"

    @property
    def is_active(self) -> bool:
        return self.status == SubscriptionStatus.ACTIVE


class PaymentStatus(models.TextChoices):
    SUCCEEDED = "succeeded", "Succeeded"
    FAILED = "failed", "Failed"


class Payment(models.Model):
    """One row per Stripe invoice; a retried invoice updates its row instead of adding one."""

    subscription = models.ForeignKey(
        Subscription, on_delete=models.PROTECT, related_name="payments"
    )
    # Zero is allowed: a 100% coupon produces a free invoice.
    amount_cents = models.PositiveIntegerField()
    currency = models.CharField(max_length=3, choices=Currency.choices)
    status = models.CharField(max_length=10, choices=PaymentStatus.choices)
    stripe_invoice_id = models.CharField(max_length=255, unique=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    # Set when the receipt email went out, so a retried task never sends it twice.
    receipt_sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = (
            models.CheckConstraint(
                condition=models.Q(currency__in=Currency.values),
                name="billing_payment_currency_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=PaymentStatus.values),
                name="billing_payment_status_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(status=PaymentStatus.FAILED) | models.Q(paid_at__isnull=False),
                name="billing_payment_succeeded_has_paid_at",
            ),
        )

    def __str__(self) -> str:
        return f"{self.stripe_invoice_id}: {self.amount_display} ({self.status})"

    @property
    def amount_display(self) -> str:
        return format_cents(self.amount_cents, self.currency)


class StripeEvent(models.Model):
    """Every Stripe webhook event we have received, saved for idempotency and debugging."""

    # The unique index makes the database the referee when Stripe delivers the same event
    # twice at the same moment; a "check, then insert" in Python would race.
    stripe_event_id = models.CharField(max_length=255, unique=True)
    event_type = models.CharField(max_length=100)
    payload = models.JSONField()
    received_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-received_at",)

    def __str__(self) -> str:
        return f"{self.event_type} ({self.stripe_event_id})"
