# ClubPass

Membership and billing API for amateur sports clubs. Clubs sell membership plans, run events
(races, trainings) and publish results. Members subscribe and pay through Stripe.

**Stack:** Python 3.12, Django 5.2 LTS, Django REST Framework, PostgreSQL 16, Redis 7, Celery,
Stripe (test mode), Docker Compose, GitHub Actions.

> Status: everything below works and is tested. The results leaderboard endpoint is in progress.

![Swagger UI with every endpoint of the API](docs/screenshots/swagger.png)

## What it does

- **Clubs and roles.** A user can belong to several clubs, with a role per club: owner, admin or
  member. Ownership can be transferred; there is always exactly one owner.
- **Membership plans and Stripe subscriptions.** Admins create monthly or yearly plans in EUR or
  PLN. Members pay through Stripe Checkout. Stripe webhooks keep the local subscription status in
  sync and grant or remove the member role.
- **Events.** Races and trainings, free or members-only. Registration checks the rules: a paid
  event needs an active subscription (owners and admins are exempt).
- **Background jobs.** Payment receipts, renewal reminders and a nightly re-sync with Stripe run
  on Celery.
- **Django Admin** for every model, with filters, search and actions.

## Contents

- [Run locally](#run-locally)
- [Screenshots](#screenshots)
- [API](#api)
- [Architecture](#architecture)
- [Design decisions](#design-decisions)
- [Stripe (test mode)](#stripe-test-mode)
- [Background jobs (Celery)](#background-jobs-celery)
- [Tests and code quality](#tests-and-code-quality)
- [Known limitations](#known-limitations)
- [Project layout](#project-layout)

## Run locally

Requirements: [Docker](https://docs.docker.com/get-docker/) and [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env
docker compose up -d                                  # db, redis, web, worker, beat
docker compose exec web python manage.py migrate
docker compose exec web python manage.py seed_demo    # demo clubs, users, events, results
```

- API docs (Swagger UI): <http://127.0.0.1:8000/api/docs/>
- Django Admin: <http://127.0.0.1:8000/admin/>
- OpenAPI schema: <http://127.0.0.1:8000/api/schema/>

`seed_demo` only runs with `DEBUG=True` and does nothing if the demo data already exists. All demo
accounts use the password `demo-password-123`:

| Email | What it shows |
| --- | --- |
| `admin@example.com` | Django Admin superuser; admin of Riverside Runners, owner of Vistula Cyclists |
| `owner@example.com` | owner of Riverside Runners |
| `marek@example.com` | member with an active subscription in both clubs |
| `kasia@example.com` | member whose last payment failed (`past_due`, cannot join paid events) |
| `outsider@example.com` | logged in, but in no club |

To try the API in Swagger: call `POST /api/v1/auth/token/` with one of the accounts above, copy
the `access` token, click **Authorize** and paste it.

Postgres and Redis are published on `127.0.0.1:5442` and `127.0.0.1:6380` (non-default ports, so
they do not clash with other local instances).

## Screenshots

A real call from Swagger UI, logged in as a demo member:

![Response of GET /api/v1/clubs/riverside-runners/events/](docs/screenshots/swagger-response.png)

Django Admin: subscriptions in every status, and race results (two runners share a time):

![Admin list of subscriptions](docs/screenshots/admin-subscriptions.png)

![Admin list of race results](docs/screenshots/admin-results.png)

## API

All endpoints are under `/api/v1/`, JSON only. Every endpoint except register, token and the
docs needs a JWT: `Authorization: Bearer <access token>`. Lists are paginated (20 per page).

| Method | Path | Who |
| --- | --- | --- |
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

Every error has the same shape, built in one place ([config/api.py](config/api.py)):

```json
{"error": {"code": "subscription_required", "message": "...", "details": {}}}
```

## Architecture

```mermaid
flowchart LR
    client["Client / Swagger UI"] -->|JWT| views["DRF views<br/>apps/*/api/"]
    stripe["Stripe"] -->|signed webhook| views
    views --> services["services.py<br/>(writes)"]
    views --> selectors["selectors.py<br/>(reads)"]
    services --> db[("PostgreSQL")]
    selectors --> db
    services --> gateway["stripe_gateway.py"] --> stripe
    services -->|after commit| redis[("Redis")]
    beat["Celery beat"] --> redis
    redis --> worker["Celery worker<br/>tasks.py"] --> services
```

Each app (`accounts`, `clubs`, `billing`, `events`) uses the same layers, as far as it needs them:

| Layer | Job | Example |
| --- | --- | --- |
| `models.py` | data and database constraints, no business logic | [billing/models.py](apps/billing/models.py) |
| `services.py` | every state change, keyword-only arguments, `transaction.atomic` | [billing/services.py](apps/billing/services.py) |
| `selectors.py` | non-trivial reads, with `select_related` / `prefetch_related` | [clubs/selectors.py](apps/clubs/selectors.py) |
| `api/` | serializers, permissions, thin views: validate, call a service, respond | [events/api/views.py](apps/events/api/views.py) |
| `tasks.py` | Celery tasks that take ids and only call services | [billing/tasks.py](apps/billing/tasks.py) |
| `admin.py` | Django Admin with filters, search and actions | [clubs/admin.py](apps/clubs/admin.py) |

The same service runs whether the caller is an API view, a webhook, a Celery task, an admin action
or the `seed_demo` command, so each business rule lives in exactly one place.

## Design decisions

1. **Rules that must always hold are database constraints.** One owner per club and at most one
   live (`active` or `past_due`) subscription per user and club are partial unique indexes;
   prices, statuses and currencies have check constraints. Serializer validation can lose a race
   between two requests; the database cannot. Services turn the `IntegrityError` into a clear
   error code.
2. **Money is integer cents plus a currency code.** Never floats, so `0.1 + 0.2` problems cannot
   reach an invoice.
3. **Stripe is the source of truth.** The local subscription status only changes through a webhook
   or an explicit sync. Subscription webhooks re-fetch the subscription from Stripe instead of
   trusting the event body, so events that arrive out of order cannot overwrite newer state.
4. **Webhooks are idempotent.** Each Stripe event id is saved in `StripeEvent` (unique) in the
   same transaction as its handling. A repeated event is acknowledged and skipped; if handling
   fails, the whole transaction rolls back, Stripe retries, and the retry is not mistaken for a
   duplicate.
5. **One module talks to Stripe.** [stripe_gateway.py](apps/billing/stripe_gateway.py) is the only
   code that calls the Stripe SDK, so tests mock one module, and an unmocked call fails the test.
   The settings refuse to start with anything but a `sk_test_` key.
6. **Emails are sent after commit, at most once.** The receipt task is queued with
   `transaction.on_commit`, so a rolled-back payment never sends an email. Tasks take ids, not
   objects, and mark what they sent (`receipt_sent_at`, `reminder_sent_for_period_end`) under a
   row lock, so a retried or duplicated task does not email twice.
7. **No N+1 queries.** List endpoints use `select_related` / `prefetch_related`, and their tests
   assert the exact number of queries with `django_assert_num_queries`.
8. **A plan's price never changes.** Stripe Prices are immutable too, and existing subscribers
   keep the price they signed up for. To charge a new price, archive the plan and create a new
   one. The Stripe Price itself is created lazily, at the plan's first checkout.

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

## Background jobs (Celery)

Celery uses Redis as the broker. Tasks take ids and only call services.

| Task | Trigger | What it does |
| --- | --- | --- |
| `send_payment_receipt` | after a paid invoice webhook commits | emails a receipt, at most once per payment |
| `resync_overdue_subscriptions` | beat, daily 03:00 UTC | re-applies Stripe's state to live subscriptions past their period end (a safety net for missed webhooks) |
| `send_renewal_reminders` | beat, daily 08:00 UTC | emails active subscribers 3 days before renewal, once per period |

Email tasks retry with backoff when the mail server fails. In development emails are printed
by the console backend (`docker compose logs worker`). In tests Celery runs eagerly.

## Tests and code quality

- **300+ pytest tests, 99% line coverage** of `apps/`. Every service has unit tests; every
  endpoint is tested for success, 401/403 and validation errors.
- **Tests use real mechanisms where it matters:** real JWTs, real HMAC-signed webhook payloads
  ([tests/helpers.py](tests/helpers.py)), real Postgres constraints. Test data comes from
  factory_boy ([tests/factories.py](tests/factories.py)).
- **Stripe is never called.** An autouse fixture makes any unmocked Stripe call fail
  ([tests/conftest.py](tests/conftest.py)).
- **mypy in strict mode** with django-stubs and djangorestframework-stubs; **ruff** for lint and
  formatting.
- **CI** ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs ruff, mypy, a missing
  migrations check and the tests against Postgres on every push to `main` and every pull request.

Tests run against the Compose Postgres, so start it first:

```bash
uv sync
docker compose up -d db
uv run pytest
uv run pytest --cov=apps --cov-report=term-missing
uv run ruff check . && uv run ruff format --check .
uv run mypy .
```

## Known limitations

- **Two checkouts at once.** If a user opens Checkout for the same club in two tabs and pays in
  both, Stripe creates two subscriptions. The database refuses the second live one, so its
  webhook keeps failing until the duplicate is canceled in Stripe. A fix would be to reuse an
  open Checkout session per user and club.
- **One platform Stripe account.** Payments go to the platform, not to each club (no Stripe
  Connect).
- **No event capacity or registration deadlines.** Registration closes when the event starts.

## Project layout

```text
config/          settings (base, dev, test), urls, celery app, error handler, OpenAPI tags
apps/accounts/   custom User model, email login
apps/clubs/      Club, ClubMembership (owner / admin / member role per club), seed_demo command
apps/billing/    MembershipPlan, Subscription, Payment, StripeEvent, Stripe gateway, Celery tasks
apps/events/     Event, Registration, Result
tests/           pytest tests, mirrors apps/, factory_boy factories
docs/            README screenshots
```
