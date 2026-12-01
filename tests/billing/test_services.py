import pytest
from django.core.exceptions import ValidationError

from apps.billing.models import BillingInterval, Currency, SubscriptionStatus
from apps.billing.selectors import active_plans, has_active_subscription
from apps.billing.services import create_plan, update_plan
from tests.factories import ClubFactory, MembershipPlanFactory, SubscriptionFactory, UserFactory

pytestmark = pytest.mark.django_db


def test_create_plan() -> None:
    club = ClubFactory.create()

    plan = create_plan(
        club=club,
        name="Standard",
        price_cents=2500,
        currency=Currency.PLN,
        interval=BillingInterval.YEAR,
    )

    assert plan.club == club
    assert plan.price_display == "25.00 PLN"
    assert plan.is_active


def test_create_plan_with_taken_name_raises_plan_name_taken() -> None:
    existing = MembershipPlanFactory.create(name="Standard")

    with pytest.raises(ValidationError) as error:
        create_plan(
            club=existing.club,
            name="Standard",
            price_cents=1000,
            currency=Currency.EUR,
            interval=BillingInterval.MONTH,
        )

    assert error.value.code == "plan_name_taken"


def test_update_plan_archives_and_renames() -> None:
    plan = MembershipPlanFactory.create(name="Old", price_cents=2500)

    update_plan(plan=plan, name="New", is_active=False)

    plan.refresh_from_db()
    assert plan.name == "New"
    assert plan.is_active is False
    assert plan.price_cents == 2500


def test_update_plan_to_taken_name_raises_plan_name_taken() -> None:
    plan = MembershipPlanFactory.create(name="Basic")
    MembershipPlanFactory.create(club=plan.club, name="Premium")

    with pytest.raises(ValidationError) as error:
        update_plan(plan=plan, name="Premium")

    assert error.value.code == "plan_name_taken"


def test_active_plans_excludes_archived_and_other_clubs() -> None:
    club = ClubFactory.create()
    cheap = MembershipPlanFactory.create(club=club, price_cents=1000)
    expensive = MembershipPlanFactory.create(club=club, price_cents=5000)
    MembershipPlanFactory.create(club=club, is_active=False)
    MembershipPlanFactory.create()

    assert list(active_plans(club=club)) == [cheap, expensive]


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (SubscriptionStatus.ACTIVE, True),
        (SubscriptionStatus.PAST_DUE, False),
        (SubscriptionStatus.INCOMPLETE, False),
        (SubscriptionStatus.CANCELED, False),
    ],
)
def test_has_active_subscription_counts_only_active(status: str, expected: bool) -> None:
    subscription = SubscriptionFactory.create(status=status)

    assert has_active_subscription(user=subscription.user, club=subscription.club) is expected


def test_has_active_subscription_is_per_club() -> None:
    subscription = SubscriptionFactory.create(status=SubscriptionStatus.ACTIVE)

    assert has_active_subscription(user=subscription.user, club=ClubFactory.create()) is False
    assert has_active_subscription(user=UserFactory.create(), club=subscription.club) is False
