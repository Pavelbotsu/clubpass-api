from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from .models import User


def register_user(*, email: str, password: str) -> User:
    try:
        # Savepoint, so a failed insert does not break an outer transaction.
        with transaction.atomic():
            return User.objects.create_user(email=email, password=password)
    except IntegrityError as error:
        # Two sign-ups with the same email at the same moment: the unique index decides.
        raise ValidationError(
            "A user with this email already exists.", code="email_taken"
        ) from error
