import factory

from apps.accounts.models import User
from apps.clubs.models import Club, ClubMembership, MembershipRole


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
