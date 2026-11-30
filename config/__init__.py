# Load the Celery app when Django starts so tasks can be sent from anywhere in the project.
from .celery import app as celery_app

__all__ = ["celery_app"]
