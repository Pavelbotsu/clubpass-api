import logging
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

import stripe
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from apps.accounts.models import User
from apps.clubs.models import Club
from apps.clubs.services import add_member, remove_member

from . import stripe_gateway
from .models import (
    LIVE_SUBSCRIPTION_STATUSES,
    MembershipPlan,
    Payment,
    PaymentStatus,
    StripeEvent,
    Subscription,
    SubscriptionStatus,
)

logger = logging.getLogger(__name__)


def _plan_name_taken() -> ValidationError:
    # A new instance per raise: a shared exception object would keep old tracebacks.
    return ValidationError("This club already has a plan with this name.", code="plan_name_taken")


def create_plan(
    *,
    club: Club,
    name: str,
    price_cents: int,
    currency: str,
    interval: str,
    description: str = "",
) -> MembershipPlan:
    try:
        # Savepoint: the unique (club, name) constraint decides, even under concurrent requests.
        with transaction.atomic():
            return MembershipPlan.objects.create(
                club=club,
                name=name,
                description=description,
                price_cents=price_cents,
                currency=currency,
                interval=interval,
            )
    except IntegrityError as error:
        raise _plan_name_taken() from error


def update_plan(
    *,
    plan: MembershipPlan,
    name: str | None = None,
    description: str | None = None,
    is_active: bool | None = None,
) -> MembershipPlan:
    # Price, currency and interval are immutable: Stripe Prices cannot change either.
    # To change the price, archive this plan and create a new one.
    if name is not None:
        plan.name = name
    if description is not None:
        plan.description = description
    if is_active is not None:
        plan.is_active = is_active
    try:
        with transaction.atomic():
            plan.save(update_fields=["name", "description", "is_active", "updated_at"])
    except IntegrityError as error:
        raise _plan_name_taken() from error
    return plan


def start_checkout(*, user: User, plan: MembershipPlan) -> str:
    """Create a Stripe Checkout Session for the plan and return its URL.

    No local Subscription is created here: it appears when Stripe confirms it by webhook.
    """
    if not plan.is_active:
        raise ValidationError("This plan is no longer available.", code="plan_inactive")
    if Subscription.objects.filter(
        user=user, club_id=plan.club_id, status__in=LIVE_SUBSCRIPTION_STATUSES
    ).exists():
        raise ValidationError(
            "You already have a subscription in this club.", code="already_subscribed"
        )
    return stripe_gateway.create_checkout_session(
        customer_id=_ensure_stripe_customer(user),
        price_id=_ensure_stripe_price(plan),
        metadata={"user_id": str(user.pk), "plan_id": str(plan.pk)},
    )


@transaction.atomic
def _ensure_stripe_customer(user: User) -> str:
    # Lock the row and check again, so two parallel checkouts create one Stripe customer.
    locked_user = User.objects.select_for_update().get(pk=user.pk)
    if not locked_user.stripe_customer_id:
        locked_user.stripe_customer_id = stripe_gateway.create_customer(
            email=locked_user.email, user_id=locked_user.pk
        )
        locked_user.save(update_fields=["stripe_customer_id"])
    return locked_user.stripe_customer_id


@transaction.atomic
def _ensure_stripe_price(plan: MembershipPlan) -> str:
    # Same pattern as the customer: one Stripe Price per plan, created on first checkout.
    # of=("self",): lock only the plan row, not the joined club row.
    locked_plan = (
        MembershipPlan.objects.select_for_update(of=("self",))
        .select_related("club")
        .get(pk=plan.pk)
    )
    if not locked_plan.stripe_price_id:
        locked_plan.stripe_price_id = stripe_gateway.create_price(
            product_name=str(locked_plan),
            unit_amount=locked_plan.price_cents,
            currency=locked_plan.currency,
            interval=locked_plan.interval,
            plan_id=locked_plan.pk,
        )
        locked_plan.save(update_fields=["stripe_price_id", "updated_at"])
    return locked_plan.stripe_price_id


# Webhooks

SUBSCRIPTION_EVENT_TYPES = frozenset(
    {
        "customer.subscription.created",
        "customer.subscription.updated",
        "customer.subscription.deleted",
    }
)
INVOICE_EVENT_STATUSES = {
    "invoice.paid": PaymentStatus.SUCCEEDED,
    "invoice.payment_failed": PaymentStatus.FAILED,
}
# Stripe has more statuses than we store. Anything missing here (trialing, paused) is ignored.
STRIPE_TO_LOCAL_STATUS = {
    "incomplete": SubscriptionStatus.INCOMPLETE,
    "active": SubscriptionStatus.ACTIVE,
    "past_due": SubscriptionStatus.PAST_DUE,
    "canceled": SubscriptionStatus.CANCELED,
    "incomplete_expired": SubscriptionStatus.CANCELED,
    "unpaid": SubscriptionStatus.PAST_DUE,
}


class SubscriptionNotSyncedError(Exception):
    """An invoice arrived before its subscription. Failing makes Stripe retry later."""


def _from_timestamp(value: int | None) -> datetime | None:
    return None if value is None else datetime.fromtimestamp(value, tz=UTC)


@transaction.atomic
def handle_stripe_event(*, event: stripe.Event) -> bool:
    """Process a verified Stripe event once. Returns False for a duplicate delivery.

    Recording the event and handling it share one transaction: if handling fails, the record
    is rolled back too, the webhook answers 500 and Stripe's retry gets a clean second chance.
    """
    try:
        with transaction.atomic():
            record = StripeEvent.objects.create(
                stripe_event_id=event.id, event_type=event.type, payload=event.to_dict()
            )
    except IntegrityError:
        # Seen before: the unique index on stripe_event_id is the idempotency check.
        return False

    if event.type in SUBSCRIPTION_EVENT_TYPES:
        sync_subscription(stripe_subscription_id=event.data.object["id"])
    elif event.type in INVOICE_EVENT_STATUSES:
        record_invoice(
            invoice=event.data.object.to_dict(), status=INVOICE_EVENT_STATUSES[event.type]
        )

    record.processed_at = timezone.now()
    record.save(update_fields=["processed_at"])
    return True


def sync_subscription(*, stripe_subscription_id: str) -> Subscription | None:
    """Copy a subscription's current state from Stripe into the database.

    It re-fetches instead of trusting the event body, because Stripe may deliver events out
    of order: an old "updated" event must not overwrite a newer state.
    """
    remote = stripe_gateway.retrieve_subscription(stripe_subscription_id)
    status = STRIPE_TO_LOCAL_STATUS.get(remote.status)
    if status is None:
        logger.warning("Ignoring subscription %s with status %s", remote.id, remote.status)
        return None

    subscription = (
        Subscription.objects.select_for_update()
        .filter(stripe_subscription_id=stripe_subscription_id)
        .first()
    )
    if subscription is None:
        subscription = _new_subscription_from_metadata(remote)
        if subscription is None:
            return None

    subscription.status = status
    # Since Stripe API 2025-03-31 the billing period lives on the subscription items.
    subscription.current_period_end = _from_timestamp(remote.items.data[0].current_period_end)
    subscription.cancel_at_period_end = remote.cancel_at_period_end
    subscription.canceled_at = _from_timestamp(remote.canceled_at)
    subscription.save()

    if status == SubscriptionStatus.ACTIVE:
        add_member(user=subscription.user, club=subscription.club)
    elif status == SubscriptionStatus.CANCELED:
        remove_member(user=subscription.user, club=subscription.club)
    return subscription


def _new_subscription_from_metadata(remote: stripe.Subscription) -> Subscription | None:
    # Our checkout puts user_id and plan_id into the subscription metadata.
    metadata = remote.metadata.to_dict()
    if "user_id" not in metadata or "plan_id" not in metadata:
        # Created outside ClubPass (for example in the Stripe dashboard): not ours to track.
        logger.warning("Subscription %s has no ClubPass metadata", remote.id)
        return None
    plan = MembershipPlan.objects.get(pk=int(metadata["plan_id"]))
    return Subscription(
        user_id=int(metadata["user_id"]),
        plan=plan,
        club_id=plan.club_id,
        stripe_subscription_id=remote.id,
    )


def record_invoice(*, invoice: Mapping[str, Any], status: str) -> None:
    """Save one Payment per Stripe invoice; a retried invoice updates its existing row."""
    # Since Stripe API 2025-03-31 the subscription id sits under parent.subscription_details.
    details = (invoice.get("parent") or {}).get("subscription_details") or {}
    stripe_subscription_id = details.get("subscription")
    if stripe_subscription_id is None:
        return  # A one-off invoice, not a membership payment.

    subscription = Subscription.objects.filter(
        stripe_subscription_id=stripe_subscription_id
    ).first()
    if subscription is None:
        raise SubscriptionNotSyncedError(stripe_subscription_id)

    existing = Payment.objects.filter(stripe_invoice_id=invoice["id"]).first()
    if existing is not None and existing.status == PaymentStatus.SUCCEEDED:
        return  # A late "payment_failed" must not undo a payment that already went through.

    succeeded = status == PaymentStatus.SUCCEEDED
    payment, _ = Payment.objects.update_or_create(
        stripe_invoice_id=invoice["id"],
        defaults={
            "subscription": subscription,
            "amount_cents": invoice["amount_paid"] if succeeded else invoice["amount_due"],
            "currency": invoice["currency"],
            "status": status,
            "paid_at": (
                _from_timestamp(invoice["status_transitions"]["paid_at"]) if succeeded else None
            ),
        },
    )
    if succeeded:
        _queue_payment_receipt(payment.pk)


def _queue_payment_receipt(payment_id: int) -> None:
    # Imported here: tasks.py imports this module, so a top-level import would be circular.
    from .tasks import send_payment_receipt as send_payment_receipt_task

    # on_commit: the email is queued only if the webhook transaction really commits.
    # A rolled-back payment must never produce a receipt.
    transaction.on_commit(lambda: send_payment_receipt_task.delay(payment_id))


@transaction.atomic
def send_payment_receipt(*, payment_id: int) -> bool:
    """Email the receipt for a succeeded payment once. Returns False if nothing was sent."""
    payment = (
        Payment.objects.select_for_update(of=("self",))
        .select_related("subscription__user", "subscription__plan__club")
        .get(pk=payment_id)
    )
    if payment.status != PaymentStatus.SUCCEEDED or payment.receipt_sent_at is not None:
        return False

    user = payment.subscription.user
    plan = payment.subscription.plan
    paid_on = f"{payment.paid_at:%Y-%m-%d}" if payment.paid_at else "-"
    send_mail(
        subject=f"Payment receipt - {plan.club.name}",
        message=(
            f"Hi {user.get_full_name() or user.email},\n\n"
            "Thank you for your payment.\n\n"
            f"Club: {plan.club.name}\n"
            f"Plan: {plan.name}\n"
            f"Amount: {payment.amount_display}\n"
            f"Paid on: {paid_on}\n"
            f"Invoice: {payment.stripe_invoice_id}\n\n"
            "ClubPass\n"
        ),
        from_email=None,  # settings.DEFAULT_FROM_EMAIL
        recipient_list=[user.email],
    )
    payment.receipt_sent_at = timezone.now()
    payment.save(update_fields=["receipt_sent_at", "updated_at"])
    return True


# Scheduled jobs (Celery beat)

RENEWAL_REMINDER_DAYS = 3


def send_renewal_reminders(*, now: datetime | None = None) -> int:
    """Email active subscribers whose renewal is close. Returns how many emails were sent."""
    now = timezone.now() if now is None else now
    due_ids = list(
        # The (status, current_period_end) index serves this query.
        Subscription.objects.filter(
            status=SubscriptionStatus.ACTIVE,
            cancel_at_period_end=False,
            current_period_end__gt=now,
            current_period_end__lte=now + timedelta(days=RENEWAL_REMINDER_DAYS),
        )
        .exclude(reminder_sent_for_period_end=F("current_period_end"))
        .values_list("pk", flat=True)
    )
    return sum(_send_renewal_reminder(subscription_id) for subscription_id in due_ids)


@transaction.atomic
def _send_renewal_reminder(subscription_id: int) -> bool:
    # Lock and check again: if the batch is retried after a mail error, people who already
    # got their reminder are skipped.
    subscription = (
        Subscription.objects.select_for_update(of=("self",))
        .select_related("user", "plan__club")
        .get(pk=subscription_id)
    )
    period_end = subscription.current_period_end
    if period_end is None or subscription.reminder_sent_for_period_end == period_end:
        return False

    user = subscription.user
    plan = subscription.plan
    send_mail(
        subject=f"Your {plan.club.name} membership renews on {period_end:%Y-%m-%d}",
        message=(
            f"Hi {user.get_full_name() or user.email},\n\n"
            f"Your plan {plan.name} ({plan.price_display}) renews automatically "
            f"on {period_end:%Y-%m-%d}.\n"
            "If you do not want to renew, cancel before that date.\n\n"
            "ClubPass\n"
        ),
        from_email=None,  # settings.DEFAULT_FROM_EMAIL
        recipient_list=[user.email],
    )
    subscription.reminder_sent_for_period_end = period_end
    subscription.save(update_fields=["reminder_sent_for_period_end", "updated_at"])
    return True


def resync_overdue_subscriptions(*, now: datetime | None = None) -> int:
    """Safety net for missed webhooks: re-apply Stripe's state to live subscriptions whose
    period has ended. Stripe stays the source of truth; nothing is canceled locally.
    """
    now = timezone.now() if now is None else now
    overdue = Subscription.objects.filter(
        status__in=LIVE_SUBSCRIPTION_STATUSES, current_period_end__lt=now
    ).values_list("stripe_subscription_id", flat=True)

    synced = 0
    for stripe_subscription_id in list(overdue):
        try:
            with transaction.atomic():
                sync_subscription(stripe_subscription_id=stripe_subscription_id)
        except stripe.StripeError:
            # One failing call must not stop the rest; tomorrow's run tries again.
            logger.exception("Could not re-sync subscription %s", stripe_subscription_id)
            continue
        synced += 1
    return synced
