from datetime import timedelta

import factory
from django.utils import timezone

from apps.accounts.models import User
from apps.billing.models import (
    MembershipPlan,
    Payment,
    PaymentStatus,
    StripeEvent,
    Subscription,
    SubscriptionStatus,
)
from apps.clubs.models import Club, ClubMembership, MembershipRole
from apps.events.models import Event, EventKind, Registration, Result


class UserFactory(factory.django.DjangoModelFactory[User]):
    class Meta:
        model = User

    email = factory.Sequence(lambda n: f"user{n}@example.com")
    password = factory.django.Password("password")


class ClubFactory(factory.django.DjangoModelFactory[Club]):
    class Meta:
        model = Club

    name = factory.Sequence(lambda n: f"Club {n}")
    slug = factory.Sequence(lambda n: f"club-{n}")


class ClubMembershipFactory(factory.django.DjangoModelFactory[ClubMembership]):
    class Meta:
        model = ClubMembership

    user = factory.SubFactory(UserFactory)
    club = factory.SubFactory(ClubFactory)
    role = MembershipRole.MEMBER


class MembershipPlanFactory(factory.django.DjangoModelFactory[MembershipPlan]):
    class Meta:
        model = MembershipPlan

    club = factory.SubFactory(ClubFactory)
    name = factory.Sequence(lambda n: f"Plan {n}")
    price_cents = 2500


class SubscriptionFactory(factory.django.DjangoModelFactory[Subscription]):
    class Meta:
        model = Subscription

    user = factory.SubFactory(UserFactory)
    plan = factory.SubFactory(MembershipPlanFactory)
    # Keep the denormalized club consistent with the plan, as the billing service will.
    club = factory.SelfAttribute("plan.club")
    status = SubscriptionStatus.ACTIVE
    stripe_subscription_id = factory.Sequence(lambda n: f"sub_test_{n}")
    current_period_end = factory.LazyFunction(lambda: timezone.now() + timedelta(days=30))


class PaymentFactory(factory.django.DjangoModelFactory[Payment]):
    class Meta:
        model = Payment

    subscription = factory.SubFactory(SubscriptionFactory)
    amount_cents = factory.SelfAttribute("subscription.plan.price_cents")
    currency = factory.SelfAttribute("subscription.plan.currency")
    status = PaymentStatus.SUCCEEDED
    stripe_invoice_id = factory.Sequence(lambda n: f"in_test_{n}")
    paid_at = factory.LazyFunction(timezone.now)


class StripeEventFactory(factory.django.DjangoModelFactory[StripeEvent]):
    class Meta:
        model = StripeEvent

    stripe_event_id = factory.Sequence(lambda n: f"evt_test_{n}")
    event_type = "invoice.paid"
    payload = factory.LazyFunction(dict)


class EventFactory(factory.django.DjangoModelFactory[Event]):
    class Meta:
        model = Event

    club = factory.SubFactory(ClubFactory)
    title = factory.Sequence(lambda n: f"Event {n}")
    kind = EventKind.RACE
    starts_at = factory.LazyFunction(lambda: timezone.now() + timedelta(days=7))


class RegistrationFactory(factory.django.DjangoModelFactory[Registration]):
    class Meta:
        model = Registration

    event = factory.SubFactory(EventFactory)
    user = factory.SubFactory(UserFactory)


class ResultFactory(factory.django.DjangoModelFactory[Result]):
    class Meta:
        model = Result

    registration = factory.SubFactory(RegistrationFactory)
    time_ms = 3_600_000
