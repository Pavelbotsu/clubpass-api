from collections.abc import Iterator
from unittest.mock import MagicMock, patch

import pytest


@pytest.fixture
def stripe_mock() -> Iterator[MagicMock]:
    """Replaces the Stripe gateway used by billing services. autospec keeps real signatures."""
    with patch("apps.billing.services.stripe_gateway", autospec=True) as gateway:
        gateway.create_customer.return_value = "cus_test_123"
        gateway.create_price.return_value = "price_test_123"
        gateway.create_checkout_session.return_value = (
            "https://checkout.stripe.com/c/pay/cs_test_123"
        )
        yield gateway
