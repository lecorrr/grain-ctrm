# Architecture

## Overview

```
 browser ──HTTPS──> nginx ──/api, /admin, /static──> Django + DRF (gunicorn) ──> PostgreSQL
   Angular app <────┘   (serves the Angular build)          │    │ /metrics        ^
                                                             │    v                 │
                                                             │  Prometheus ──> Grafana
                                                             │                      │
                              Celery beat ──> Redis <── Celery worker ──────────────┘
                              (18:15 close of day,       (price import, snapshots,
                               02:30 reconciliation)      reconciliation)
```

The API, the worker and beat are one code base and one image, started with different
commands. Exactly one beat runs. Errors from all three go to Sentry when it is configured.

## Backend apps

| App | Owns | May use |
|---|---|---|
| `core` | domain error base class, pagination, permissions, JSON logging, metrics, health checks | |
| `accounts` | user model, roles and their permissions, sign-in endpoints | `core` |
| `refdata` | commodities, counterparties, books and who trades in them | `accounts`, `core` |
| `trading` | contracts, deliveries, every change to them (`services.py`) | `refdata` and below |
| `market` | prices, price providers, the import, the forward curve | `refdata` and below |
| `risk` | positions, MTM, snapshots, exposure, the close-of-day task | everything above |
| `demo` | demo data, the volume dataset, the benchmark | everything |

`trading` and `market` do not know about each other. The table is an import-linter contract
in `backend/pyproject.toml`; CI fails when an import breaks it.

## Contracts

```
draft ──confirm──> confirmed ──complete──> completed
  │                    │
  └──────cancel────────┴──cancel (no deliveries yet)──> cancelled
```

- Quantities are tonnes to the kilogram (`numeric(12, 3)`); prices and amounts are USD
  (`numeric(19, 2)`). `delivery_month` is a generated column, the month of `delivery_from`,
  and the position bucket.
- Views never save a contract. Every change goes through `trading/services.py`, which loads
  the rows it decides on with `SELECT ... FOR UPDATE`. Locks are always taken counterparty
  first, then contract, so two operations cannot deadlock.
- **Credit**: confirming adds the contract's notional to the counterparty's open notional
  (open tonnes times contract price of its confirmed contracts) and refuses if that passes
  the credit limit. The counterparty row lock serialises confirmations.
- **Deliveries**: a ticket is recorded once per contract; the delivered total stays within
  `quantity * (1 +- tolerance)`. `contracts.delivered_quantity` is kept equal to the sum of
  the tickets inside the same transaction, which saves the position query a join over a
  million rows. A nightly task reports any contract where the two disagree.
- The database holds the same rules as named `CHECK` and `UNIQUE` constraints
  (`contracts_delivered_within_tolerance`, `deliveries_one_per_ticket` and the rest). The
  service gives the readable error; the constraint is the last word. Each constraint has a
  test that breaks it.

## Positions and valuation

For a bucket (commodity and delivery month, per book in snapshots):

```
mtm = market_price * (long_qty - short_qty) - (long_cost - short_cost)
```

where quantities are the open tonnes of confirmed contracts and costs are those tonnes at
the contract prices. This equals the sum of `side * open_qty * (market_price - contract_price)`
over the contracts, which a Hypothesis test checks against random portfolios.

The market price is the latest one published on or before the price date for that commodity
and delivery month. `risk/positions.py` builds the totals with the ORM and joins prices with
`LATERAL`, so the lookup runs once per bucket ([why](docs/performance.md)).

Snapshots are written once per business day by one `INSERT ... SELECT` that reuses the same
query, after deleting that day's rows, so a rerun replaces rather than duplicates. A
snapshot records the positions at the time it runs: rerunning an old day values today's
open contracts at that day's prices.

## Close of day

Beat starts `risk.close_of_day`, which chains two tasks: `market.import_prices`, then
`risk.snapshot_positions`. The snapshot only runs after the import succeeded, so a day is
never valued at stale prices. The import retries with backoff while the source is
unavailable (no file yet) and fails at once on a malformed file.

Price sources implement `PriceProvider` in `market/providers.py`: `SyntheticProvider` for
demos and load tests, `CsvDirectoryProvider` for files dropped by a market data feed. A new
source is a new class there and a new value of `MARKET_DATA_PROVIDER`.

## Access

| Role | Sees | Can do |
|---|---|---|
| Traders | contracts and positions of the books they are members of | create, edit drafts, confirm, cancel, complete, record deliveries in those books |
| Risk managers | every book, the exposure report | change credit limits |

- The browser authenticates with Django's session cookie (`HttpOnly`, `SameSite=Lax`,
  `Secure` behind HTTPS). Changes carry the CSRF token, which Angular copies from the
  `csrftoken` cookie into `X-CSRFToken`. No token is stored in JavaScript.
- No session: 401. A role without the permission: 403. A contract in a book the user cannot
  see: 404, the same as one that does not exist, so ids cannot be probed. The services check
  the trader's book again, so a task or a script cannot skip the rule.
- Passwords are hashed with Argon2 and need 15 characters. Sign-in is throttled per client
  address and answers the same for a wrong user and a wrong password.

## Threat model

| Boundary | What could go wrong | Decision |
|---|---|---|
| Browser to nginx | session theft, clickjacking, injected scripts | session cookie only, CSP without inline scripts, `frame-ancestors 'none'` |
| nginx to Django | a spoofed client address beating the login throttle, or a spoofed scheme | `NUM_PROXIES=1`: only nginx's `X-Forwarded-For` entry counts, and `X-Forwarded-Proto` is read only behind a proxy |
| Request to data | a trader reading or changing another book | querysets filtered by book membership, re-checked in the services; tests cover every route |
| Concurrent requests | two confirmations sharing one credit line, over-delivery | row locks, constraints, tests with real concurrent transactions |
| Price file to database | a partial or wrong curve valuing positions | the whole file is refused on any bad line |
| Running queries | one slow statement holding a connection | `statement_timeout` per process type |
| Dependencies and CI | a poisoned package or action | lock files, `npm ci` without install scripts, actions pinned to commits, audits and a secret scan in CI, a week's delay on updates |
| Django admin | password guessing on its sign-in page, which is not throttled | accepted for local use; in production serve `/admin/` on a private network only |

Not covered here: the production TLS setup, backups and a real attacker's test.

## Frontend

Standalone Angular components with signals; data is read with `httpResource` and changed
through small services. Pages are lazy-loaded routes. `core/` holds the API types, the
session (restored at start-up), the route guard and an interceptor that sends the user to
sign in when a session expires. Contract filters live in the query string, so a filtered
list can be shared.

## Observability

- One JSON log line per request with a request id (taken from nginx), route, status,
  duration and SQL statement count. The id is returned in `X-Request-ID`.
- `/metrics` for Prometheus: requests, latency and SQL statements per request, by route.
  gunicorn workers share one metrics directory so a scrape sees all of them; the app does not
  start if it cannot write there.
- `/healthz` says the process is up; `/readyz` checks PostgreSQL and Redis.
- PostgreSQL in Compose preloads `pg_stat_statements`.
