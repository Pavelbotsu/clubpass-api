from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.accounts.models import User
from apps.clubs.models import Club

from . import stripe_gateway
from .models import LIVE_SUBSCRIPTION_STATUSES, MembershipPlan, Subscription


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
