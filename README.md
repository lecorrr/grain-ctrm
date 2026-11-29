# grain-ctrm

Commodity trading and risk management for a grain desk: physical purchase and sale
contracts, weighbridge deliveries against them, daily forward prices, open positions with
their mark-to-market value, and counterparty credit limits.

Django and Django REST Framework on PostgreSQL, Celery for the end-of-day jobs, and an
Angular frontend. The position query, the credit checks and the contract list were measured
on 300,000 contracts and a million deliveries; [docs/performance.md](docs/performance.md)
has the numbers and the query plans.

## What is in it

- **Contracts** go from draft to confirmed to completed (or cancelled). Confirming checks the
  counterparty's credit limit under a row lock, so two traders cannot spend the same
  headroom. Quantities over 10,000,000 t and prices over 100,000 USD/t are refused as
  mistyped. Every rule is also a named constraint in PostgreSQL.
- **Deliveries** are weighbridge tickets. A contract accepts its quantity plus or minus its
  tolerance (5% by default), and completes once the minimum is in.
- **Positions** show open tonnes per commodity and delivery month, valued at the latest
  price published by a chosen date. One SQL statement builds them; a `LATERAL` join finds
  each bucket's price.
- **Close of day** (Celery beat, weekdays 18:15 Kyiv time) imports the day's prices and
  snapshots positions per book. A nightly job checks stored delivered quantities against
  the tickets.
- **Access**: traders see and trade their own books; risk managers see everything, change
  credit limits and read the exposure report, but cannot trade.

## Stack

| Part | Used for |
|---|---|
| Python 3.12, Django 6.1, DRF 3.18 | API, admin, session auth with CSRF |
| PostgreSQL 18 | generated columns, partial covering indexes, `LATERAL`, row locks |
| Celery 5.7, Redis 8 | close of day, reconciliation, login throttling |
| Angular 22, TypeScript | position ladder, contracts, deliveries (signals, `httpResource`) |
| pytest, Hypothesis, Vitest, Playwright | unit, property, concurrency and end-to-end tests |
| ruff, mypy `--strict`, import-linter, ESLint | static checks, enforced in CI |
| Docker Compose, nginx, GitHub Actions | local stack and pipeline |
| Sentry, Prometheus, Grafana | errors, request metrics, a dashboard |

## Run it

You need Docker with the Compose plugin. Ports are published on 127.0.0.1 only.

```bash
python3 scripts/make_env.py
docker compose up -d --build
docker compose exec web python manage.py seed_demo
```

`seed_demo` prints the password of three users: `trader` (Export wheat, Feed grains),
`trader2` (Oilseeds) and `risk` (risk manager).

| What | Where |
|---|---|
| App | http://127.0.0.1:8040 |
| API docs (Swagger UI) | http://127.0.0.1:8040/api/v1/docs/ |
| Django admin | http://127.0.0.1:8040/admin/ (`docker compose exec web python manage.py createsuperuser`) |
| PostgreSQL, Redis | 127.0.0.1:5438, 127.0.0.1:6385 |

Metrics and a Grafana dashboard come up with the `observability` profile:

```bash
docker compose --profile observability up -d
```

Grafana is on http://127.0.0.1:3040 (user `admin`, password `GRAFANA_ADMIN_PASSWORD` in
`.env`) and Prometheus on http://127.0.0.1:9040. Errors go to Sentry when `SENTRY_DSN` is set.

## Develop

The app runs on the host; PostgreSQL and Redis come from Compose.

```bash
docker compose up -d postgres redis
make -C backend install seed run      # API on http://127.0.0.1:8000
cd frontend && npm ci && npm start    # http://localhost:4200, /api goes to :8000
```

Checks, the same ones CI runs:

```bash
make check
```

That is `make -C backend check` (ruff, mypy, import contracts, migration and OpenAPI checks,
pytest with branch coverage) and `npm run check` in `frontend` (Prettier, ESLint, type
checks, Vitest, production build). Backend tests need the Compose PostgreSQL and Redis.

End-to-end tests run Playwright against the app and the real API:

```bash
make -C backend e2e-server            # demo data with a known password, then the API
cd frontend && npm start              # in a second terminal
cd frontend && npx playwright install chromium && npm run e2e
```

Performance work has its own database and commands; see
[docs/performance.md](docs/performance.md).

## Configuration

`scripts/make_env.py` writes `.env` with fresh secrets. The backend reads:

| Variable | Default | Meaning |
|---|---|---|
| `DJANGO_SECRET_KEY` | required | Django's signing key |
| `DATABASE_URL` | required | `postgres://user:password@host:port/name` |
| `REDIS_URL` | required | Celery broker and cache |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | host names the app answers to |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | empty | origins allowed to post, such as `https://ctrm.example.com` |
| `DJANGO_SECURE_COOKIES` | `true` | send cookies over HTTPS only |
| `DJANGO_DEBUG` | `false` | Django's debug pages; never on in production |
| `DB_STATEMENT_TIMEOUT_MS` | `15000` | longest SQL statement; workers get 120000 |
| `DB_CONN_MAX_AGE` | `60` | seconds a database connection is kept for reuse |
| `MARKET_DATA_PROVIDER` | `synthetic` | `synthetic`, or `csv` for `prices-YYYY-MM-DD.csv` files |
| `MARKET_DATA_DIR` | `market-data/` | where the `csv` provider looks |
| `DJANGO_STATIC_ROOT` | `staticfiles/` | where `collectstatic` writes; the image uses `/app/staticfiles` |
| `LOGIN_THROTTLE_RATE` | `10/min` | sign-in attempts per client address |
| `NUM_PROXIES` | `0` | proxies in front of the app; their `X-Forwarded-For` and `X-Forwarded-Proto` are trusted |
| `LOG_LEVEL` | `INFO` | lowest level written to the JSON log |
| `SENTRY_DSN` | empty | report errors to Sentry when set |
| `SENTRY_ENVIRONMENT` | `production` | environment name on Sentry events |
| `SENTRY_TRACES_SAMPLE_RATE` | `0.0` | share of requests traced in Sentry |
| `PROMETHEUS_MULTIPROC_DIR` | empty | where gunicorn workers share metrics; must be writable, or the app does not start |
| `WEB_CONCURRENCY` | `3` in Compose | gunicorn worker processes |

A price file has the header `commodity,delivery_month,price`, one row per commodity and
month (`WHEAT,2027-03,231.25`). A file with any bad line is refused whole.

## Layout

```
backend/
  src/grain_ctrm/     settings, URLs, Celery app
    accounts/         user, roles, sign-in endpoints
    refdata/          commodities, counterparties, books
    trading/          contracts, deliveries and the services that change them
    market/           prices, price providers, forward curve
    risk/             positions, MTM, snapshots, exposure
    core/             errors, pagination, logging, metrics, health checks
    demo/             seed_demo, seed_volume and perf_report commands
  tests/
frontend/
  src/app/core/       API types, auth, formatting
  src/app/features/   positions, contracts, sign-in
  e2e/                Playwright tests
deploy/               Prometheus and Grafana provisioning
docs/                 performance notes and query plans
```

[ARCHITECTURE.md](ARCHITECTURE.md) explains how the parts fit together and why.
