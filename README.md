# ClubPass

Membership and billing API for amateur sports clubs. Clubs sell membership plans, run events
(races, trainings) and publish results with leaderboards. Members subscribe and pay through Stripe.

**Stack:** Python 3.12, Django 5.2 LTS, Django REST Framework, PostgreSQL 16, Redis 7, Celery,
Stripe (test mode), Docker Compose, GitHub Actions.

> Work in progress. Implemented so far: domain models with database constraints, Django Admin,
> the REST API for accounts, clubs, plans, events and registrations, Stripe subscriptions
> (Checkout and webhooks) and Celery background jobs. The leaderboard comes next.

## Run locally

Requirements: [Docker](https://docs.docker.com/get-docker/) and [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env
docker compose up -d                                  # db, redis, web, worker, beat
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
```

- Admin: http://127.0.0.1:8000/admin/
- API docs (Swagger UI): http://127.0.0.1:8000/api/docs/

Postgres and Redis are published on `127.0.0.1:5442` and `127.0.0.1:6380` (non-default ports, so
they do not clash with other local instances).

## API

All endpoints are under `/api/v1/`, JSON only. Every endpoint except register, token and the
docs needs a JWT: `Authorization: Bearer <access token>`. Lists are paginated (20 per page).

| Method | Path | Who |
|---|---|---|
| POST | `auth/register/` | anyone |
| POST | `auth/token/`, `auth/token/refresh/` | anyone |
| GET | `auth/me/` | logged in |
| GET, POST | `clubs/` | logged in (the creator becomes owner) |
| GET, PATCH | `clubs/{slug}/` | GET: logged in, PATCH: owner or admin |
| GET | `clubs/{slug}/members/` | owner or admin |
| PATCH | `clubs/{slug}/members/{id}/` | owner |
| POST | `clubs/{slug}/transfer-ownership/` | owner |
| GET, POST | `clubs/{slug}/plans/` | GET: logged in, POST: owner or admin |
| PATCH | `clubs/{slug}/plans/{id}/` | owner or admin |
| POST | `clubs/{slug}/plans/{id}/checkout/` | logged in (returns a Stripe Checkout URL) |
| GET, POST | `clubs/{slug}/events/?kind=race&upcoming=true` | GET: logged in, POST: owner or admin |
| GET, PATCH | `clubs/{slug}/events/{id}/` | GET: logged in, PATCH: owner or admin |
| GET | `clubs/{slug}/events/{id}/registrations/` | owner or admin |
| POST, DELETE | `clubs/{slug}/events/{id}/registration/` | logged in (register or cancel yourself) |
| POST | `billing/webhooks/stripe/` | Stripe only (checked by signature, not login) |

Every error has the same shape:

```json
{"error": {"code": "subscription_required", "message": "...", "details": {}}}
```

## Stripe (test mode)

The app refuses to start with anything but a test key (`sk_test_...`). Payment flow:

1. `POST .../plans/{id}/checkout/` creates the Stripe customer and price on first use and
   returns a Checkout URL.
2. The user pays on Stripe's page.
3. Stripe calls the webhook. Each event is stored in `StripeEvent` (unique event id) in the same
   transaction as its handling, so a repeated event is skipped and a failed one is retried.
   Subscription events re-fetch the subscription from Stripe, so delivery order does not matter.
4. An active subscription gives the user the `member` role in the club; cancellation removes it.

To try it locally with the [Stripe CLI](https://docs.stripe.com/stripe-cli)
(`winget install Stripe.StripeCli`):

```bash
stripe login
stripe listen --forward-to 127.0.0.1:8000/api/v1/billing/webhooks/stripe/
# Put the printed whsec_... into .env as STRIPE_WEBHOOK_SECRET, and your test secret key
# from https://dashboard.stripe.com/test/apikeys as STRIPE_SECRET_KEY, then:
docker compose up -d --build --force-recreate web
```

Start a checkout through the API, open the returned URL and pay with the test card
`4242 4242 4242 4242` (any future date, any CVC). The webhook events appear in the
`stripe listen` window and in Django Admin under Stripe events.

The test suite never calls Stripe: the gateway module is mocked, and an unmocked call fails.

## Background jobs (Celery)

Celery uses Redis as the broker. Tasks take ids and only call services.

| Task | Trigger | What it does |
|---|---|---|
| `send_payment_receipt` | after a paid invoice webhook commits | emails a receipt, at most once per payment |
| `resync_overdue_subscriptions` | beat, daily 03:00 UTC | re-applies Stripe's state to live subscriptions past their period end (a safety net for missed webhooks) |
| `send_renewal_reminders` | beat, daily 08:00 UTC | emails active subscribers 3 days before renewal, once per period |

Email tasks retry with backoff when the mail server fails. In development emails are printed
by the console backend (`docker compose logs worker`). In tests Celery runs eagerly.

## Development

Tests run against the Compose Postgres, so start it first:

```bash
uv sync
docker compose up -d db
uv run pytest
uv run pytest --cov=apps --cov-report=term-missing
uv run ruff check . && uv run ruff format --check .
uv run mypy .
```

## Project layout

```
config/          settings (base, dev, test), urls, celery app
apps/accounts/   custom User model, email login
apps/clubs/      Club, ClubMembership (owner / admin / member role per club)
apps/billing/    MembershipPlan, Subscription, Payment, StripeEvent
apps/events/     Event, Registration, Result
tests/           pytest tests, mirrors apps/, factory_boy factories
```
