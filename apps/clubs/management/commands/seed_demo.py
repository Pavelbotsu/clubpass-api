"""Fill a development database with a small, fixed set of demo data."""

from datetime import datetime, timedelta
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.billing.models import (
    BillingInterval,
    Currency,
    MembershipPlan,
    Payment,
    PaymentStatus,
    Subscription,
    SubscriptionStatus,
)
from apps.billing.services import create_plan
from apps.clubs.models import Club, ClubMembership, MembershipRole
from apps.clubs.services import add_member, change_member_role, create_club
from apps.events.models import EventKind, Registration, Result
from apps.events.services import create_event, register_for_event

DEMO_PASSWORD = "demo-password-123"
DEMO_CLUB_SLUG = "riverside-runners"

# email, first name, last name, subscription status, race category, race time in ms.
# Marek and Piotr finish in the same time, so the leaderboard has a tie to show.
SUBSCRIBERS = (
    ("marek@example.com", "Marek", "Nowak", SubscriptionStatus.ACTIVE, "M", 2_460_000),
    ("piotr@example.com", "Piotr", "Zielinski", SubscriptionStatus.ACTIVE, "M", 2_460_000),
    ("tomasz@example.com", "Tomasz", "Wisniewski", SubscriptionStatus.ACTIVE, "M", 2_535_000),
    ("ewa@example.com", "Ewa", "Lewandowska", SubscriptionStatus.ACTIVE, "F", 2_610_000),
    ("kasia@example.com", "Katarzyna", "Wojcik", SubscriptionStatus.PAST_DUE, "F", 2_712_000),
    ("jan@example.com", "Jan", "Kowalczyk", SubscriptionStatus.CANCELED, "", None),
)


class Command(BaseCommand):
    help = "Create demo users, clubs, plans, subscriptions, events and results (DEBUG only)."

    def handle(self, *args: Any, **options: Any) -> None:
        # The demo users share a known password, so this must never run against real data.
        if not settings.DEBUG:
            raise CommandError("seed_demo only runs with DEBUG=True.")

        if Club.objects.filter(slug=DEMO_CLUB_SLUG).exists():
            self.stdout.write("Demo data already exists, nothing to do.")
            return

        with transaction.atomic():
            self._seed()

        self.stdout.write(self.style.SUCCESS("Demo data created."))
        self.stdout.write(f"Log in with any of these emails and the password {DEMO_PASSWORD}:")
        self.stdout.write("  owner@example.com     owner of Riverside Runners")
        self.stdout.write(
            "  admin@example.com     admin of Riverside Runners, owner of Vistula, Django Admin"
        )
        self.stdout.write("  marek@example.com     member with an active subscription")
        self.stdout.write("  kasia@example.com     member whose payment failed (past_due)")
        self.stdout.write("  outsider@example.com  logged-in user with no club")

    def _seed(self) -> None:
        owner = _create_user("owner@example.com", "Anna", "Kowalska")
        # Superuser too, so a fresh clone can open Django Admin without createsuperuser.
        # The API ignores is_staff: club permissions come only from ClubMembership roles.
        admin = User.objects.create_superuser(
            email="admin@example.com",
            password=DEMO_PASSWORD,
            first_name="Bartek",
            last_name="Mazur",
        )
        outsider = _create_user("outsider@example.com", "Olga", "Szymanska")

        runners = create_club(
            owner=owner,
            name="Riverside Runners",
            slug=DEMO_CLUB_SLUG,
            description="Weekly trainings and local races.",
        )
        add_member(user=admin, club=runners)
        change_member_role(
            membership=ClubMembership.objects.get(user=admin, club=runners),
            role=MembershipRole.ADMIN,
        )
        monthly = create_plan(
            club=runners,
            name="Standard",
            price_cents=2500,
            currency=Currency.EUR,
            interval=BillingInterval.MONTH,
        )
        create_plan(
            club=runners,
            name="Annual",
            price_cents=25000,
            currency=Currency.EUR,
            interval=BillingInterval.YEAR,
        )

        # A second club in PLN: one user can hold different roles in different clubs.
        cyclists = create_club(owner=admin, name="Vistula Cyclists", slug="vistula-cyclists")
        cyclists_plan = create_plan(
            club=cyclists,
            name="Monthly",
            price_cents=8000,
            currency=Currency.PLN,
            interval=BillingInterval.MONTH,
        )

        autumn_race = create_event(
            club=runners,
            title="Autumn 10K",
            kind=EventKind.RACE,
            starts_at=_days_from_now(-14),
            location="Riverside Park",
            is_paid=True,
        )
        winter_race = create_event(
            club=runners,
            title="Winter 5K",
            kind=EventKind.RACE,
            starts_at=_days_from_now(21),
            location="Riverside Park",
            is_paid=True,
        )
        training = create_event(
            club=runners,
            title="Tuesday intervals",
            kind=EventKind.TRAINING,
            starts_at=_days_from_now(3),
            location="City stadium",
        )

        for email, first_name, last_name, status, category, time_ms in SUBSCRIBERS:
            user = _create_user(email, first_name, last_name)
            _subscribe(user=user, plan=monthly, status=status)
            if time_ms is not None:
                # The race is over, so register_for_event would refuse; this is history.
                registration = Registration.objects.create(
                    event=autumn_race, user=user, category=category
                )
                Result.objects.create(registration=registration, time_ms=time_ms)

        marek = User.objects.get(email="marek@example.com")
        _subscribe(user=marek, plan=cyclists_plan, status=SubscriptionStatus.ACTIVE)

        # Upcoming registrations go through the service, so the seed proves the rules hold.
        register_for_event(user=marek, event=winter_race, category="M")
        register_for_event(user=User.objects.get(email="ewa@example.com"), event=winter_race)
        register_for_event(user=outsider, event=training)


def _create_user(email: str, first_name: str, last_name: str) -> User:
    return User.objects.create_user(
        email=email, password=DEMO_PASSWORD, first_name=first_name, last_name=last_name
    )


def _days_from_now(days: int) -> datetime:
    return (timezone.now() + timedelta(days=days)).replace(
        hour=9, minute=0, second=0, microsecond=0
    )


def _subscribe(*, user: User, plan: MembershipPlan, status: str) -> None:
    """Store what the Stripe webhooks would have stored. The ids are fake on purpose."""
    now = timezone.now()
    number = Subscription.objects.count() + 1
    canceled = status == SubscriptionStatus.CANCELED
    # A future period end keeps the nightly re-sync from asking Stripe about fake ids.
    period_end = now - timedelta(days=10) if canceled else now + timedelta(days=30)
    subscription = Subscription.objects.create(
        user=user,
        club=plan.club,
        plan=plan,
        status=status,
        stripe_subscription_id=f"sub_demo_{number}",
        current_period_end=period_end,
        canceled_at=period_end if canceled else None,
    )
    paid = status != SubscriptionStatus.PAST_DUE
    paid_at = period_end - timedelta(days=30) if paid else None
    Payment.objects.create(
        subscription=subscription,
        amount_cents=plan.price_cents,
        currency=plan.currency,
        status=PaymentStatus.SUCCEEDED if paid else PaymentStatus.FAILED,
        stripe_invoice_id=f"in_demo_{number}",
        paid_at=paid_at,
        # Marked as sent, so the receipt task never emails demo addresses.
        receipt_sent_at=paid_at,
    )
    # Same role rule as the webhook: a live subscription makes you a member.
    if not canceled:
        add_member(user=user, club=plan.club)
