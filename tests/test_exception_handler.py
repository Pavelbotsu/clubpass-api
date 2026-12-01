import stripe
from django.core.exceptions import PermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404
from rest_framework.exceptions import NotFound, ValidationError

from config.api import exception_handler


def test_django_validation_error_from_a_service_becomes_400_with_its_code() -> None:
    error = DjangoValidationError("Subscription required.", code="subscription_required")

    response = exception_handler(error, {})

    assert response is not None
    assert response.status_code == 400
    assert response.data == {
        "error": {
            "code": "subscription_required",
            "message": "Subscription required.",
            "details": {},
        }
    }


def test_drf_validation_error_keeps_field_details() -> None:
    response = exception_handler(ValidationError({"name": ["This field is required."]}), {})

    assert response is not None
    assert response.status_code == 400
    assert response.data["error"]["code"] == "validation_error"
    assert response.data["error"]["details"] == {"name": ["This field is required."]}


def test_api_exception_uses_its_default_code() -> None:
    response = exception_handler(NotFound(), {})

    assert response is not None
    assert response.status_code == 404
    assert response.data["error"]["code"] == "not_found"


def test_django_http404_is_wrapped() -> None:
    response = exception_handler(Http404(), {})

    assert response is not None
    assert response.status_code == 404
    assert response.data["error"]["code"] == "not_found"


def test_django_permission_denied_is_wrapped() -> None:
    response = exception_handler(PermissionDenied(), {})

    assert response is not None
    assert response.status_code == 403
    assert response.data["error"]["code"] == "permission_denied"


def test_unexpected_exception_is_left_to_django() -> None:
    assert exception_handler(RuntimeError("boom"), {}) is None


def test_stripe_error_becomes_502_without_leaking_details() -> None:
    response = exception_handler(stripe.APIConnectionError("secret internal detail"), {})

    assert response is not None
    assert response.status_code == 502
    assert response.data["error"]["code"] == "payment_provider_error"
    assert "secret internal detail" not in str(response.data)
