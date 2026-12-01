import logging
from typing import Any

import stripe
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

logger = logging.getLogger(__name__)


def _error(code: str, message: str, details: Any) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": details}}


def exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    """Give every API error the same shape: {"error": {"code", "message", "details"}}."""
    # Services raise Django's ValidationError so they do not depend on DRF.
    # Its code (e.g. "subscription_required") becomes the API error code.
    if isinstance(exc, DjangoValidationError):
        return Response(
            _error(exc.code or "invalid", exc.messages[0], {}),
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Stripe failing is not our bug: answer 502 and keep Stripe's details in the server log.
    if isinstance(exc, stripe.StripeError):
        logger.exception("Stripe request failed")
        return Response(
            _error("payment_provider_error", "The payment provider is not available.", {}),
            status=status.HTTP_502_BAD_GATEWAY,
        )

    response = drf_exception_handler(exc, context)
    if response is None:
        # Not an API error: let Django turn it into a 500 and log it.
        return None

    if isinstance(exc, ValidationError):
        response.data = _error("validation_error", "Invalid input.", response.data)
    elif isinstance(exc, APIException):
        # Most details are strings; simplejwt's token errors carry a dict with a "detail" key.
        detail = exc.detail
        message = str(detail.get("detail", detail)) if isinstance(detail, dict) else str(detail)
        response.data = _error(exc.default_code, message, {})
    else:
        # Django's Http404 and PermissionDenied, already converted to a status by DRF.
        code = "not_found" if response.status_code == 404 else "permission_denied"
        response.data = _error(code, str(response.data.get("detail", "")), {})
    return response
