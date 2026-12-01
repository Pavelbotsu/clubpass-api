from .base import *  # noqa: F403

# Hashing passwords properly is deliberately slow; tests create many users.
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

# Fixed dummy keys: even with real test keys in .env, a test that forgets to mock Stripe
# fails instead of touching the developer's Stripe account.
STRIPE_SECRET_KEY = "sk_test_dummy_key_for_tests"
STRIPE_WEBHOOK_SECRET = "whsec_dummy_secret_for_tests"

CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
