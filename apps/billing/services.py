from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.clubs.models import Club

from .models import MembershipPlan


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
