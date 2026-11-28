# Performance

What the main queries cost at production size, how that was measured, and what changed
because of it.

## Dataset and method

`seed_volume` loads a deterministic dataset (seed 42, as of 2026-11-27) through `COPY`:

| Table | Rows |
|---|---:|
| contracts | 300,000 (104,197 confirmed, the rest draft, completed or cancelled) |
| deliveries | 1,035,140 |
| market_prices | 56,448 (3 years of daily forward curves, 6 commodities x 12 months) |

10 books, 400 counterparties, 20 traders. Contracts spread over two years back and one
year forward, so positions and history queries see a realistic mix of states.

`perf_report` runs every variant inside a transaction that is rolled back. Variants that
drop an index rely on PostgreSQL's transactional DDL, so nothing changes for good. Each
variant gets 2 warm-up runs, then 15 measured runs; the table shows the median on a warm
cache. The plan of each variant's slowest statement is saved with
`EXPLAIN (ANALYZE, BUFFERS)` in [perf/plans](perf/plans).

Measured on PostgreSQL 18.7, a 2 vCPU VM (Xeon 2.1 GHz), `shared_buffers = 512MB`,
`random_page_cost = 1.1`. Medians move by up to a fifth between runs on that VM, and
absolute numbers depend on the machine; the ratios are the point. The table is one run.

Reproduce with the Compose stack running:

```bash
make -C backend perf-load   # creates ctrm_perf and loads it, about half a minute
make -C backend perf
```

## Results

| Case | Variant | Median ms | SQL statements |
|---|---|---:|---:|
| Open positions, all books | as built | 38.9 | 1 |
| | without `contracts_open_by_bucket` | 50.1 | 1 |
| | open tonnes summed from deliveries | 377.7 | 1 |
| | rows aggregated in Python | 440.5 | 223 |
| Open positions, one trader's books | as built | 21.2 | 1 |
| `GET /api/v1/contracts/`, first page | risk manager, every book | 15.5 | 5 |
| | trader, own books | 17.0 | 5 |
| Page of 50 contracts at row 150,000 | keyset (cursor) | 3.9 | 1 |
| | `OFFSET` | 99.9 | 1 |
| Serialise a page of 50 contracts | `select_related` | 7.2 | 1 |
| | lazy foreign keys (N+1) | 90.2 | 151 |
| Open notional of the busiest counterparty | as built | 0.9 | 1 |
| | without `contracts_open_by_counterparty` | 1.4 | 1 |
| End-of-day snapshot | one `INSERT ... SELECT` | 68.0 | 4 |
| | rows aggregated in Python | 604.6 | 373 |
| Credit exposure report | one join and `GROUP BY` | 53.2 | 1 |
| | subquery per counterparty | 94.2 | 1 |
| Nightly delivered-quantity check | as built | 343.3 | 1 |

The five statements of an API request are the session, the user, the user's and the
group's permissions, and one page with its joins.

## Findings

### 1. The price lookup ran once per contract

The first version of the position query was a single ORM aggregation with the market price
as a correlated `Subquery` in the same `.annotate()`. On the volume data it took 576 ms,
slower than streaming the rows into Python. The plan
([first-version](perf/plans/first-version)) showed why:

```
HashAggregate  (actual time=609.330..609.704 rows=222.00 loops=1)
  Group Key: contracts.commodity_id, contracts.delivery_month, (SubPlan 1)
  ->  Index Only Scan using contracts_open_by_bucket on contracts  (... rows=104197.00 loops=1)
        SubPlan 1
          ->  Index Only Scan Backward using market_prices_one_per_day on market_prices
                (actual time=0.005..0.005 rows=0.95 loops=104197)
```

Django puts a `Subquery` annotation into the `GROUP BY`, so PostgreSQL evaluated it for
each of the 104,197 contracts instead of each of the 222 buckets. The query now builds the
totals with the ORM and looks the price up with a `LATERAL` join on them
([risk/positions.py](../backend/src/grain_ctrm/risk/positions.py)):

```
Nested Loop Left Join  (actual time=17.139..32.000 rows=222.00 loops=1)
  ->  Finalize GroupAggregate  (actual time=17.106..30.141 rows=222.00 loops=1)
        ->  Parallel Index Only Scan using contracts_open_by_bucket on contracts  (... Heap Fetches: 0)
  ->  Index Only Scan Backward using market_prices_one_per_day on market_prices m  (... loops=222)
```

Positions went from 576 ms to 39 ms and the end-of-day snapshot, which reuses the query
per book, from 605 ms to 68 ms. `test_market_price_is_looked_up_once_per_bucket_not_per_contract`
reads the plan with `EXPLAIN (FORMAT JSON)` and fails if the price lookup loops more than
once per bucket; it fails against the first version.

### 2. Delivered quantity is stored on the contract

`record_delivery` adds each ticket to `contracts.delivered_quantity` under the contract's
row lock, a `CHECK` keeps it within the tolerance, and a nightly task compares it with the
sum of deliveries. Summing a million deliveries on every read instead costs 378 ms against
39 ms, and that variant does not even look up prices.

### 3. Partial covering indexes

Only confirmed contracts are open, about a third of the table. `contracts_open_by_bucket`
indexes `(commodity_id, delivery_month)` for those rows and includes every column the
aggregation reads, so positions come from an index-only scan with `Heap Fetches: 0`
(50 ms with a sequential scan, 39 ms with the index, 7 MB).
`contracts_open_by_counterparty` does the same for credit checks and the exposure report.

Index-only scans depend on the visibility map. After a bulk load the pages are not marked
all-visible until vacuumed, and every row is fetched from the table again; `seed_volume`
ends with `VACUUM (ANALYZE)` for that reason.

### 4. An annotation used three times ran three times

The first exposure report annotated each counterparty with a subquery, then filtered and
sorted on it. The ORM copies the subquery into the `SELECT`, the `WHERE` and the
`ORDER BY`, so the plan had three subplans, each run for all 400 counterparties. One join
with a `GROUP BY` reads the open contracts once: 94 ms down to 53 ms.

### 5. Paging and N+1

The contract list pages by keyset on the primary key. At row 150,000 `OFFSET` walks
150,051 index entries to throw them away (100 ms); the keyset reads 51 (4 ms). Serialising
a page without `select_related` issues 151 statements instead of one; the list endpoint's
tests assert that its statement count does not grow with the number of contracts.

## Finding slow queries in a running system

- Every request is logged with `duration_ms` and `db_queries`, and Prometheus gets the
  same as `ctrm_http_request_duration_seconds` and `ctrm_http_request_db_statements` per
  route. A route whose statement count grows with its result size is an N+1.
- The Compose PostgreSQL preloads `pg_stat_statements`:

  ```sql
  SELECT calls, round(mean_exec_time::numeric, 1) AS mean_ms, query
  FROM pg_stat_statements
  ORDER BY total_exec_time DESC
  LIMIT 10;
  ```

- Web requests run with a 15 s `statement_timeout` (`DB_STATEMENT_TIMEOUT_MS`), so a
  runaway query fails instead of holding a connection.
