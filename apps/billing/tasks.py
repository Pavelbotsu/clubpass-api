"""Celery tasks. They take ids (not model objects) and only call services."""

from smtplib import SMTPException

from celery import shared_task

from . import services

# An unreachable or failing mail server is temporary: retry with growing delays.
EMAIL_RETRY = {
    "autoretry_for": (SMTPException, ConnectionError),
    "retry_backoff": True,
    "max_retries": 5,
}


@shared_task(**EMAIL_RETRY)
def send_payment_receipt(payment_id: int) -> bool:
    return services.send_payment_receipt(payment_id=payment_id)


@shared_task(**EMAIL_RETRY)
def send_renewal_reminders() -> int:
    return services.send_renewal_reminders()


@shared_task
def resync_overdue_subscriptions() -> int:
    return services.resync_overdue_subscriptions()
