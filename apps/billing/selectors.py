from django.db.models import QuerySet

from apps.accounts.models import User
from apps.clubs.models import Club

from .models import MembershipPlan, Subscription, SubscriptionStatus


def active_plans(*, club: Club) -> QuerySet[MembershipPlan]:
    return club.plans.filter(is_active=True).order_by("price_cents", "id")


def has_active_subscription(*, user: User, club: Club) -> bool:
    # past_due does not count: the user agreed that a failed payment blocks paid events.
    return Subscription.objects.filter(
        user=user, club=club, status=SubscriptionStatus.ACTIVE
    ).exists()
