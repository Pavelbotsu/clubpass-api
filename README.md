# ClubPass

Membership and billing API for amateur sports clubs. Clubs sell membership plans, run events
(races, trainings) and publish results with leaderboards. Members subscribe and pay through Stripe.

**Stack:** Python 3.12, Django 5.2 LTS, Django REST Framework, PostgreSQL 16, Redis 7, Celery,
Stripe (test mode), Docker Compose, GitHub Actions.

> Work in progress. Implemented so far: domain models with database constraints, Django Admin,
> and the REST API for accounts, clubs, plans, events and registrations.
> Stripe payments, Celery tasks and the leaderboard come next.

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
| GET, POST | `clubs/{slug}/events/?kind=race&upcoming=true` | GET: logged in, POST: owner or admin |
| GET, PATCH | `clubs/{slug}/events/{id}/` | GET: logged in, PATCH: owner or admin |
| GET | `clubs/{slug}/events/{id}/registrations/` | owner or admin |
| POST, DELETE | `clubs/{slug}/events/{id}/registration/` | logged in (register or cancel yourself) |

Every error has the same shape:

```json
{"error": {"code": "subscription_required", "message": "...", "details": {}}}
```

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
