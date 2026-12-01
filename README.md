# ClubPass

Membership and billing API for amateur sports clubs. Clubs sell membership plans, run events
(races, trainings) and publish results with leaderboards. Members subscribe and pay through Stripe.

**Stack:** Python 3.12, Django 5.2 LTS, Django REST Framework, PostgreSQL 16, Redis 7, Celery,
Stripe (test mode), Docker Compose, GitHub Actions.

> Work in progress. Implemented so far: project scaffold, custom user model with email login,
> and the domain models (clubs, billing, events) with database constraints and Django Admin.
> The REST API comes next.

## Run locally

Requirements: [Docker](https://docs.docker.com/get-docker/) and [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env
docker compose up -d                                  # db, redis, web, worker, beat
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
```

Admin: http://127.0.0.1:8000/admin/

Postgres and Redis are published on `127.0.0.1:5442` and `127.0.0.1:6380` (non-default ports, so
they do not clash with other local instances).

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
