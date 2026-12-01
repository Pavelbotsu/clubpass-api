import pytest
from django.core.exceptions import ImproperlyConfigured

from config.settings.base import ensure_stripe_test_key


def test_stripe_test_key_is_accepted() -> None:
    assert ensure_stripe_test_key("sk_test_abc") == "sk_test_abc"


@pytest.mark.parametrize("key", ["sk_live_abc", "rk_live_abc", "", "abc"])
def test_anything_but_a_test_key_is_refused(key: str) -> None:
    with pytest.raises(ImproperlyConfigured):
        ensure_stripe_test_key(key)
