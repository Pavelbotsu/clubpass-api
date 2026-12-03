from datetime import timedelta
from pathlib import Path
from typing import Any

import django_stubs_ext
import environ
from celery.schedules import crontab
from django.core.exceptions import ImproperlyConfigured

# Lets Django classes take type parameters at runtime (e.g. UserAdmin[User]) for strict mypy.
django_stubs_ext.monkeypatch()


def ensure_stripe_test_key(key: str) -> str:
    # ClubPass is a portfolio project: refuse to start with a live Stripe key.
    if not key.startswith("sk_test_"):
        raise ImproperlyConfigured("STRIPE_SECRET_KEY must be a test key (sk_test_...).")
    return key


BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
# A local .env file is optional: in Docker and CI the variables come from the environment.
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY: str = env("SECRET_KEY")
DEBUG: bool = env.bool("DEBUG", default=False)
ALLOWED_HOSTS: list[str] = env.list("ALLOWED_HOSTS", default=[])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "apps.accounts",
    "apps.clubs",
    "apps.billing",
    "apps.events",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {"default": env.db("DATABASE_URL")}

AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    # Secure by default: an endpoint has to opt out of login explicitly.
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_RENDERER_CLASSES": ("rest_framework.renderers.JSONRenderer",),
    "DEFAULT_PARSER_CLASSES": ("rest_framework.parsers.JSONParser",),
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "EXCEPTION_HANDLER": "config.api.exception_handler",
    "DEFAULT_SCHEMA_CLASS": "config.schema.AppTaggedAutoSchema",
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=1),
}

SPECTACULAR_SETTINGS: dict[str, Any] = {
    "TITLE": "ClubPass API",
    "DESCRIPTION": "Membership and billing API for amateur sports clubs.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    # Order and descriptions of the groups in Swagger UI (tags come from config.schema).
    "TAGS": [
        {"name": "accounts", "description": "Sign up, JWT tokens and the current user."},
        {"name": "clubs", "description": "Clubs, members, roles and ownership transfer."},
        {"name": "billing", "description": "Membership plans and Stripe Checkout."},
        {"name": "events", "description": "Races and trainings, and registration for them."},
    ],
}

STRIPE_SECRET_KEY = ensure_stripe_test_key(env("STRIPE_SECRET_KEY"))
STRIPE_WEBHOOK_SECRET: str = env("STRIPE_WEBHOOK_SECRET")
# Where Stripe Checkout sends the user back. A real frontend would own these pages.
CHECKOUT_SUCCESS_URL: str = env(
    "CHECKOUT_SUCCESS_URL", default="http://127.0.0.1:8000/checkout/success/"
)
CHECKOUT_CANCEL_URL: str = env(
    "CHECKOUT_CANCEL_URL", default="http://127.0.0.1:8000/checkout/cancel/"
)

DEFAULT_FROM_EMAIL: str = env("DEFAULT_FROM_EMAIL", default="ClubPass <no-reply@clubpass.local>")

CELERY_BROKER_URL: str = env("CELERY_BROKER_URL")
CELERY_TASK_ALWAYS_EAGER = False
CELERY_TIMEZONE = "UTC"
CELERY_BEAT_SCHEDULE: dict[str, dict[str, object]] = {
    # Before the reminders, so they are based on fresh subscription state.
    "resync-overdue-subscriptions": {
        "task": "apps.billing.tasks.resync_overdue_subscriptions",
        "schedule": crontab(hour=3, minute=0),
    },
    "send-renewal-reminders": {
        "task": "apps.billing.tasks.send_renewal_reminders",
        "schedule": crontab(hour=8, minute=0),
    },
}
