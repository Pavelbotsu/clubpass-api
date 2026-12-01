import json
import time
from collections.abc import Iterator
from unittest.mock import MagicMock, patch

import pytest
import stripe

from apps.billing import stripe_gateway
from tests.helpers import stripe_signature


@pytest.fixture
def client() -> Iterator[MagicMock]:
    with patch("apps.billing.stripe_gateway._client") as make_client:
        yield make_client.return_value


def test_create_customer_sends_email_and_user_id(client: MagicMock) -> None:
    client.v1.customers.create.return_value.id = "cus_1"

    assert stripe_gateway.create_customer(email="ann@example.com", user_id=7) == "cus_1"
    client.v1.customers.create.assert_called_once_with(
        params={"email": "ann@example.com", "metadata": {"user_id": "7"}}
    )


def test_create_price_is_recurring(client: MagicMock) -> None:
    client.v1.prices.create.return_value.id = "price_1"

    price_id = stripe_gateway.create_price(
        product_name="Club: Plan", unit_amount=2500, currency="pln", interval="year", plan_id=3
    )

    assert price_id == "price_1"
    params = client.v1.prices.create.call_args.kwargs["params"]
    assert params["unit_amount"] == 2500
    assert params["currency"] == "pln"
    assert params["recurring"] == {"interval": "year"}


def test_create_checkout_session_is_a_subscription_with_metadata(client: MagicMock) -> None:
    client.v1.checkout.sessions.create.return_value.url = "https://checkout.stripe.com/x"

    url = stripe_gateway.create_checkout_session(
        customer_id="cus_1", price_id="price_1", metadata={"user_id": "7", "plan_id": "3"}
    )

    assert url == "https://checkout.stripe.com/x"
    params = client.v1.checkout.sessions.create.call_args.kwargs["params"]
    assert params["mode"] == "subscription"
    assert params["line_items"] == [{"price": "price_1", "quantity": 1}]
    assert params["subscription_data"] == {"metadata": {"user_id": "7", "plan_id": "3"}}


def test_create_checkout_session_without_url_raises(client: MagicMock) -> None:
    client.v1.checkout.sessions.create.return_value.url = None

    with pytest.raises(RuntimeError):
        stripe_gateway.create_checkout_session(customer_id="c", price_id="p", metadata={})


# Signature verification runs the real Stripe code: nothing is mocked here.

PAYLOAD = json.dumps(
    {"id": "evt_1", "object": "event", "type": "invoice.paid", "data": {"object": {}}}
).encode()


def test_construct_event_accepts_valid_signature() -> None:
    event = stripe_gateway.construct_event(payload=PAYLOAD, signature=stripe_signature(PAYLOAD))

    assert event.id == "evt_1"
    assert event.type == "invoice.paid"


def test_construct_event_rejects_wrong_secret() -> None:
    signature = stripe_signature(PAYLOAD, secret="whsec_someone_else")

    with pytest.raises(stripe.SignatureVerificationError):
        stripe_gateway.construct_event(payload=PAYLOAD, signature=signature)


def test_construct_event_rejects_tampered_payload() -> None:
    signature = stripe_signature(PAYLOAD)
    tampered = PAYLOAD.replace(b"invoice.paid", b"invoice.void")

    with pytest.raises(stripe.SignatureVerificationError):
        stripe_gateway.construct_event(payload=tampered, signature=signature)


def test_construct_event_rejects_old_timestamp() -> None:
    # Stripe's default tolerance is 5 minutes; this blocks replaying captured requests.
    signature = stripe_signature(PAYLOAD, timestamp=int(time.time()) - 3600)

    with pytest.raises(stripe.SignatureVerificationError):
        stripe_gateway.construct_event(payload=PAYLOAD, signature=signature)


def test_unmocked_stripe_call_fails_loudly() -> None:
    # Guards the suite-wide fixture that keeps tests away from the real Stripe API.
    with pytest.raises(RuntimeError, match="must be mocked"):
        stripe_gateway.create_customer(email="ann@example.com", user_id=1)
