from io import StringIO

import pytest
from django.core import mail
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from pytest_django.fixtures import Settings

from apps.accounts.models import User
from apps.billing.models import Payment, Subscription, SubscriptionStatus
from apps.clubs.management.commands.seed_demo import DEMO_PASSWORD
from apps.clubs.models import Club, ClubMembership, MembershipRole
from apps.clubs.selectors import get_role
from apps.events.models import Event, Registration, Result
from apps.events.services import register_for_event

pytestmark = pytest.mark.django_db


@pytest.fixture
def seeded(settings: Settings) -> str:
    settings.DEBUG = True
    output = StringIO()
    call_command("seed_demo", stdout=output)
    return output.getvalue()


def _user(email: str) -> User:
    return User.objects.get(email=email)


def test_refuses_to_run_without_debug(settings: Settings) -> None:
    settings.DEBUG = False

    with pytest.raises(CommandError, match="DEBUG"):
        call_command("seed_demo", stdout=StringIO())

    assert not User.objects.exists()


def test_prints_the_demo_logins(seeded: str) -> None:
    assert "Demo data created." in seeded
    assert DEMO_PASSWORD in seeded
    assert "owner@example.com" in seeded


def test_demo_users_can_log_in_with_the_demo_password(seeded: str) -> None:
    assert _user("marek@example.com").check_password(DEMO_PASSWORD)


def test_only_the_demo_admin_can_open_django_admin(seeded: str) -> None:
    staff = list(User.objects.filter(is_staff=True).values_list("email", flat=True))

    assert staff == ["admin@example.com"]
    assert _user("admin@example.com").is_superuser


def test_creates_two_clubs_with_their_roles(seeded: str) -> None:
    runners = Club.objects.get(slug="riverside-runners")
    cyclists = Club.objects.get(slug="vistula-cyclists")
    admin = _user("admin@example.com")

    assert get_role(user=_user("owner@example.com"), club=runners) == MembershipRole.OWNER
    assert get_role(user=admin, club=runners) == MembershipRole.ADMIN
    assert get_role(user=admin, club=cyclists) == MembershipRole.OWNER
    assert not ClubMembership.objects.filter(user=_user("outsider@example.com")).exists()


def test_creates_subscriptions_in_every_status_the_demo_needs(seeded: str) -> None:
    statuses = list(Subscription.objects.values_list("status", flat=True))

    assert statuses.count(SubscriptionStatus.ACTIVE) == 5
    assert statuses.count(SubscriptionStatus.PAST_DUE) == 1
    assert statuses.count(SubscriptionStatus.CANCELED) == 1
    assert Payment.objects.count() == Subscription.objects.count()


def test_live_subscribers_are_members_and_canceled_ones_are_not(seeded: str) -> None:
    runners = Club.objects.get(slug="riverside-runners")

    assert get_role(user=_user("marek@example.com"), club=runners) == MembershipRole.MEMBER
    assert get_role(user=_user("kasia@example.com"), club=runners) == MembershipRole.MEMBER
    assert get_role(user=_user("jan@example.com"), club=runners) is None


def test_past_race_has_results_with_a_tie(seeded: str) -> None:
    race = Event.objects.get(title="Autumn 10K")
    men_times = list(
        Result.objects.filter(registration__event=race, registration__category="M").values_list(
            "time_ms", flat=True
        )
    )

    assert Result.objects.filter(registration__event=race).count() == 5
    assert len(men_times) != len(set(men_times))


def test_upcoming_events_have_registrations(seeded: str) -> None:
    assert Registration.objects.filter(event__title="Winter 5K").count() == 2
    assert Registration.objects.filter(event__title="Tuesday intervals").count() == 1


def test_seeded_data_follows_the_paid_event_rules(seeded: str) -> None:
    winter_race = Event.objects.get(title="Winter 5K")

    register_for_event(user=_user("tomasz@example.com"), event=winter_race)
    for email in ("kasia@example.com", "outsider@example.com"):
        with pytest.raises(ValidationError) as error:
            register_for_event(user=_user(email), event=winter_race)
        assert error.value.code == "subscription_required"


def test_sends_no_emails(seeded: str) -> None:
    assert mail.outbox == []


def test_second_run_changes_nothing(seeded: str) -> None:
    counts_before = (User.objects.count(), Subscription.objects.count(), Result.objects.count())
    output = StringIO()

    call_command("seed_demo", stdout=output)

    counts_after = (User.objects.count(), Subscription.objects.count(), Result.objects.count())
    assert counts_after == counts_before
    assert "already exists" in output.getvalue()
