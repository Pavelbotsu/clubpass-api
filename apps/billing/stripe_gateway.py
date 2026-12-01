"""The only module that talks to the Stripe API. Tests replace these functions with mocks."""

import stripe
from django.conf import settings


def _client() -> stripe.StripeClient:
    return stripe.StripeClient(settings.STRIPE_SECRET_KEY)


def create_customer(*, email: str, user_id: int) -> str:
    customer = _client().v1.customers.create(
        params={"email": email, "metadata": {"user_id": str(user_id)}}
    )
    return customer.id


def create_price(
    *, product_name: str, unit_amount: int, currency: str, interval: str, plan_id: int
) -> str:
    price = _client().v1.prices.create(
        params={
            "unit_amount": unit_amount,
            "currency": currency,
            "recurring": {"interval": interval},
            "product_data": {"name": product_name},
            "metadata": {"plan_id": str(plan_id)},
        }
    )
    return price.id


def create_checkout_session(*, customer_id: str, price_id: str, metadata: dict[str, str]) -> str:
    session = _client().v1.checkout.sessions.create(
        params={
            "mode": "subscription",
            "customer": customer_id,
            "line_items": [{"price": price_id, "quantity": 1}],
            # Copied onto the Stripe Subscription, so webhooks know the user and plan.
            "subscription_data": {"metadata": metadata},
            "success_url": settings.CHECKOUT_SUCCESS_URL,
            "cancel_url": settings.CHECKOUT_CANCEL_URL,
        }
    )
    if session.url is None:
        raise RuntimeError("Stripe returned a checkout session without a URL.")
    return session.url


def retrieve_subscription(subscription_id: str) -> stripe.Subscription:
    return _client().v1.subscriptions.retrieve(subscription_id)


def construct_event(*, payload: bytes, signature: str) -> stripe.Event:
    """Verify the Stripe-Signature header and parse the event. Raises on a bad signature."""
    # The SDK types construct_event as returning Any; the annotation restores the real type.
    event: stripe.Event = stripe.Webhook.construct_event(
        payload, signature, settings.STRIPE_WEBHOOK_SECRET
    )
    return event
