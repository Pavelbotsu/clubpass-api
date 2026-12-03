from smtplib import SMTPException

import pytest
from django.core import mail

from apps.billing import tasks
from apps.billing.models import PaymentStatus
from apps.billing.services import send_payment_receipt
from tests.factories import PaymentFactory

pytestmark = pytest.mark.django_db


def test_receipt_is_emailed_to_the_subscriber() -> None:
    payment = PaymentFactory.create(
        subscription__user__email="ann@example.com",
        subscription__plan__club__name="Riverside Runners",
        subscription__plan__name="Standard",
        amount_cents=2500,
        stripe_invoice_id="in_123",
    )

    assert send_payment_receipt(payment_id=payment.pk) is True

    assert len(mail.outbox) == 1
    email = mail.outbox[0]
    assert email.to == ["ann@example.com"]
    assert email.subject == "Payment receipt - Riverside Runners"
    assert "Standard" in email.body
    assert "25.00 EUR" in email.body
    assert "in_123" in email.body
    payment.refresh_from_db()
    assert payment.receipt_sent_at is not None


def test_receipt_is_sent_only_once() -> None:
    payment = PaymentFactory.create()

    send_payment_receipt(payment_id=payment.pk)
    second = send_payment_receipt(payment_id=payment.pk)

    assert second is False
    assert len(mail.outbox) == 1


def test_failed_payment_gets_no_receipt() -> None:
    payment = PaymentFactory.create(status=PaymentStatus.FAILED, paid_at=None)

    assert send_payment_receipt(payment_id=payment.pk) is False
    assert mail.outbox == []


def test_receipt_task_calls_the_service() -> None:
    # Celery runs eagerly in tests (CELERY_TASK_ALWAYS_EAGER), so delay() executes right away.
    payment = PaymentFactory.create()

    result = tasks.send_payment_receipt.delay(payment.pk)

    assert result.get() is True
    assert len(mail.outbox) == 1


def test_email_tasks_retry_on_mail_server_errors() -> None:
    assert SMTPException in tasks.send_payment_receipt.autoretry_for
    assert ConnectionError in tasks.send_payment_receipt.autoretry_for
