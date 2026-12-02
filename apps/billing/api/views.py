from typing import cast

import stripe
from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import APIException
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.billing import selectors, services, stripe_gateway
from apps.billing.models import MembershipPlan
from apps.clubs.api.permissions import ClubScopedMixin, IsClubAdminOrOwner

from .serializers import CheckoutSessionSerializer, PlanSerializer, PlanUpdateSerializer


class PlanListCreateView(ClubScopedMixin, generics.ListAPIView[MembershipPlan]):
    serializer_class = PlanSerializer

    def get_permissions(self) -> list[BasePermission]:
        if self.request.method == "POST":
            return [IsAuthenticated(), IsClubAdminOrOwner()]
        return [IsAuthenticated()]

    def get_queryset(self) -> QuerySet[MembershipPlan]:
        return selectors.active_plans(club=self.get_club())

    @extend_schema(request=PlanSerializer, responses={201: PlanSerializer})
    def post(self, request: Request, club_slug: str) -> Response:
        serializer = PlanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        plan = services.create_plan(club=self.get_club(), **serializer.validated_data)
        return Response(PlanSerializer(plan).data, status=status.HTTP_201_CREATED)


class PlanDetailView(ClubScopedMixin, APIView):
    permission_classes = (IsAuthenticated, IsClubAdminOrOwner)

    @extend_schema(request=PlanUpdateSerializer, responses=PlanSerializer)
    def patch(self, request: Request, club_slug: str, plan_id: int) -> Response:
        # Archived plans are included so they can be activated again.
        plan = get_object_or_404(MembershipPlan, pk=plan_id, club=self.get_club())
        serializer = PlanUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        plan = services.update_plan(plan=plan, **serializer.validated_data)
        return Response(PlanSerializer(plan).data)


class CheckoutView(ClubScopedMixin, APIView):
    """Start paying for a plan: returns the Stripe Checkout page to send the user to."""

    @extend_schema(request=None, responses={201: CheckoutSessionSerializer})
    def post(self, request: Request, club_slug: str, plan_id: int) -> Response:
        plan = get_object_or_404(MembershipPlan, pk=plan_id, club=self.get_club())
        checkout_url = services.start_checkout(user=cast(User, request.user), plan=plan)
        return Response({"checkout_url": checkout_url}, status=status.HTTP_201_CREATED)


class InvalidStripeSignature(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "invalid_signature"
    default_detail = "Missing or invalid Stripe signature."


class StripeWebhookView(APIView):
    """Receives events from Stripe. The signature, not a user login, proves who is calling."""

    authentication_classes = ()
    permission_classes = (AllowAny,)

    @extend_schema(exclude=True)  # Called by Stripe only, so it is left out of the public docs.
    def post(self, request: Request) -> Response:
        signature = request.headers.get("Stripe-Signature")
        if not signature:
            raise InvalidStripeSignature()
        try:
            # The raw body is needed: re-serialized JSON would not match the signature.
            event = stripe_gateway.construct_event(payload=request.body, signature=signature)
        except (ValueError, stripe.SignatureVerificationError) as error:
            raise InvalidStripeSignature() from error

        processed = services.handle_stripe_event(event=event)
        return Response({"received": True, "duplicate": not processed})
