from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import User
from apps.clubs.models import Club
from tests.factories import ClubMembershipFactory


def api_client_for(user: User) -> APIClient:
    """An API client that sends a real JWT, so tests go through the actual auth layer."""
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")
    return client


def api_client_with_role(club: Club, role: str) -> APIClient:
    """A new user with the given role in the club, logged in."""
    membership = ClubMembershipFactory.create(club=club, role=role)
    return api_client_for(membership.user)


def count_queries(client: Client, url: str) -> int:
    """GET the url and return how many SQL queries it ran."""
    with CaptureQueriesContext(connection) as context:
        response = client.get(url)
    assert response.status_code == 200
    return len(context.captured_queries)
