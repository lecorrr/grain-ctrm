"""Time the queries that matter on the volume dataset and save their query plans.

Every variant runs inside a transaction that is rolled back, so variants that drop an index
or write snapshots leave the database as it was. Results are the median of --runs runs on
a warm cache, after two warm-up runs.
"""

import logging
import re
import statistics
import time
import warnings
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import connection, transaction
from django.db.models import (
    Count,
    DecimalField,
    F,
    OuterRef,
    Q,
    QuerySet,
    Subquery,
    Sum,
    Value,
)
from django.db.models.functions import Coalesce, NullIf, Round
from django.test import Client
from django.test.utils import CaptureQueriesContext

from grain_ctrm.accounts.models import User
from grain_ctrm.demo.management.commands.seed_volume import DEFAULT_AS_OF
from grain_ctrm.market.models import MarketPrice
from grain_ctrm.refdata.models import Book, Counterparty
from grain_ctrm.risk.exposure import counterparty_exposure
from grain_ctrm.risk.models import PositionSnapshot
from grain_ctrm.risk.positions import position_buckets
from grain_ctrm.risk.snapshots import snapshot_positions
from grain_ctrm.trading.models import Contract, Side, Status
from grain_ctrm.trading.queries import open_notional, open_notional_of
from grain_ctrm.trading.serializers import ContractSerializer
from grain_ctrm.trading.tasks import reconcile_delivered_quantities

WARM_UP_RUNS = 2
_EXPLAINABLE = re.compile(
    r"\s*(SELECT|INSERT|UPDATE|DELETE|MERGE|WITH|VALUES|DECLARE)\b", re.IGNORECASE
)
DEEP_PAGE_ROW = 150_000

# The alternative to keeping delivered_quantity on the contract: sum the deliveries on read.
# It leaves out the price lookups, so it does less work than the query it is compared with.
OPEN_QUANTITY_FROM_DELIVERIES = """
    SELECT c.commodity_id, c.delivery_month,
           SUM(GREATEST(c.quantity - COALESCE(d.delivered, 0), 0))
               FILTER (WHERE c.side = 'buy') AS long_qty,
           SUM(GREATEST(c.quantity - COALESCE(d.delivered, 0), 0))
               FILTER (WHERE c.side = 'sell') AS short_qty
    FROM contracts c
    LEFT JOIN (
        SELECT contract_id, SUM(quantity) AS delivered FROM deliveries GROUP BY contract_id
    ) d ON d.contract_id = c.id
    WHERE c.status = 'confirmed'
    GROUP BY c.commodity_id, c.delivery_month
"""


@dataclass(frozen=True)
class Variant:
    label: str
    run: Callable[[], object]
    setup_sql: tuple[str, ...] = ()
    explain: bool = True


@dataclass(frozen=True)
class Case:
    key: str
    title: str
    variants: tuple[Variant, ...]


@dataclass
class _Counter:
    count: int = 0

    def __call__(self, execute: Callable[..., Any], sql: str, *args: Any) -> Any:
        self.count += 1
        return execute(sql, *args)


class Command(BaseCommand):
    help = "Time the main queries on the volume dataset (see seed_volume) and save their plans."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--as-of", type=date.fromisoformat, default=DEFAULT_AS_OF)
        parser.add_argument("--runs", type=int, default=9)
        parser.add_argument("--plans-dir", type=Path, help="Write EXPLAIN output here")
        parser.add_argument("--only", default="", help="Only cases whose key contains this")

    def handle(self, *args: Any, **options: Any) -> None:
        if not Contract.objects.exists():
            raise CommandError("No contracts here; load them with seed_volume first.")
        runs: int = options["runs"]
        if runs < 1:
            raise CommandError("--runs must be at least 1")
        plans_dir: Path | None = options["plans_dir"]
        if plans_dir:
            plans_dir.mkdir(parents=True, exist_ok=True)
        logging.getLogger("grain_ctrm.request").setLevel(logging.WARNING)
        # The test client starts WhiteNoise, which looks for collected static files.
        warnings.filterwarnings("ignore", message="No directory at")

        self.stdout.write(_dataset_summary())
        self.stdout.write("| Case | Variant | Median ms | SQL statements |")
        self.stdout.write("|---|---|---:|---:|")
        for case in build_cases(options["as_of"]):
            if options["only"] not in case.key:
                continue
            for variant in case.variants:
                median_ms, statements, plan = measure(variant, runs)
                self.stdout.write(
                    f"| {case.title} | {variant.label} | {median_ms:,.1f} | {statements} |"
                )
                if plans_dir and plan:
                    name = f"{case.key}--{_slug(variant.label)}.txt"
                    (plans_dir / name).write_text(plan, encoding="utf-8")


def measure(variant: Variant, runs: int) -> tuple[float, int, str]:
    durations = []
    counter = _Counter()
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL statement_timeout = 0")
            for sql in variant.setup_sql:
                cursor.execute(sql)
        for attempt in range(WARM_UP_RUNS + runs):
            counter.count = 0
            with connection.execute_wrapper(counter):
                started = time.perf_counter()
                variant.run()
                elapsed = time.perf_counter() - started
            if attempt >= WARM_UP_RUNS:
                durations.append(elapsed)
        plan = _explain_slowest_statement(variant.run) if variant.explain else ""
        transaction.set_rollback(True)
    return statistics.median(durations) * 1000, counter.count, plan


def _explain_slowest_statement(run: Callable[[], object]) -> str:
    """Run the variant once to find its slowest statement, then replay the same statements
    with that one under EXPLAIN ANALYZE, so it meets the state it met the first time."""
    with transaction.atomic(), CaptureQueriesContext(connection) as captured:
        run()
        transaction.set_rollback(True)
    statements = [query["sql"] for query in captured.captured_queries]
    # Savepoints and SET can be the slowest on tiny data, but EXPLAIN does not take them.
    explainable = [
        (float(query["time"]), index)
        for index, query in enumerate(captured.captured_queries)
        if _EXPLAINABLE.match(query["sql"])
    ]
    slowest = max(explainable)[1]
    plan = ""
    with transaction.atomic(), connection.cursor() as cursor:
        for index, sql in enumerate(statements):
            if index == slowest:
                cursor.execute(f"EXPLAIN (ANALYZE, BUFFERS) {sql}")
                plan = "\n".join(row[0] for row in cursor.fetchall())
            else:
                cursor.execute(sql)
        transaction.set_rollback(True)
    return f"{statements[slowest]}\n\n{plan}\n"


def build_cases(as_of: date) -> list[Case]:
    risk = User.objects.get(username="volume-risk")
    trader = User.objects.get(username="volume-trader-00")
    trader_books = Book.objects.visible_to(trader)
    busiest = (
        Contract.objects.filter(status=Status.CONFIRMED)
        .values("counterparty_id")
        .annotate(n=Count("id"))
        .order_by("-n")
        .values_list("counterparty_id", flat=True)[0]
    )
    deep_row = min(DEEP_PAGE_ROW, Contract.objects.count() // 2)
    deep_page_id = Contract.objects.order_by("-id").values_list("id", flat=True)[deep_row]
    page = Contract.objects.select_related("book", "counterparty", "commodity").order_by("-id")
    drop = "DROP INDEX {}".format

    return [
        Case(
            "positions",
            "Open positions, all books",
            (
                Variant("as built", lambda: list(position_buckets(as_of=as_of))),
                Variant(
                    "without contracts_open_by_bucket",
                    lambda: list(position_buckets(as_of=as_of)),
                    setup_sql=(drop("contracts_open_by_bucket"),),
                ),
                Variant(
                    "open tonnes summed from deliveries",
                    lambda: _fetch(OPEN_QUANTITY_FROM_DELIVERIES),
                ),
                Variant(
                    "rows aggregated in Python",
                    lambda: _buckets_in_python(as_of, by_book=False),
                    explain=False,
                ),
            ),
        ),
        Case(
            "positions-trader",
            "Open positions, one trader's books",
            (Variant("as built", lambda: list(position_buckets(as_of=as_of, books=trader_books))),),
        ),
        Case(
            "contracts-api",
            "GET /api/v1/contracts/ (first page)",
            (
                Variant("risk manager, every book", _api_get(risk, "/api/v1/contracts/")),
                Variant("trader, own books", _api_get(trader, "/api/v1/contracts/")),
            ),
        ),
        Case(
            "contracts-page",
            f"Page of 50 contracts at row {deep_row:,}",
            (
                Variant("keyset (cursor)", lambda: list(page.filter(id__lt=deep_page_id)[:51])),
                Variant("OFFSET", lambda: list(page[deep_row : deep_row + 51])),
            ),
        ),
        Case(
            "contracts-serialize",
            "Serialise a page of 50 contracts",
            (
                Variant("select_related", lambda: _serialize(page[:50])),
                Variant(
                    "lazy foreign keys (N+1)",
                    lambda: _serialize(Contract.objects.order_by("-id")[:50]),
                    explain=False,
                ),
            ),
        ),
        Case(
            "credit-check",
            "Open notional of the busiest counterparty",
            (
                Variant("as built", lambda: open_notional_of(busiest)),
                Variant(
                    "without contracts_open_by_counterparty",
                    lambda: open_notional_of(busiest),
                    setup_sql=(drop("contracts_open_by_counterparty"),),
                ),
            ),
        ),
        Case(
            "snapshot",
            "End-of-day snapshot",
            (
                Variant("one INSERT ... SELECT", lambda: snapshot_positions(as_of)),
                Variant(
                    "rows aggregated in Python", lambda: _snapshot_in_python(as_of), explain=False
                ),
            ),
        ),
        Case(
            "exposure",
            "Credit exposure report",
            (
                Variant("one join and GROUP BY", lambda: list(counterparty_exposure())),
                Variant("subquery per counterparty", lambda: list(_exposure_by_subquery())),
            ),
        ),
        Case(
            "reconcile",
            "Nightly delivered-quantity check",
            (Variant("as built", reconcile_delivered_quantities),),
        ),
    ]


def _fetch(sql: str) -> list[tuple[Any, ...]]:
    with connection.cursor() as cursor:
        cursor.execute(sql)
        rows: list[tuple[Any, ...]] = cursor.fetchall()
    return rows


def _api_get(user: User, url: str) -> Callable[[], object]:
    client = Client(SERVER_NAME="localhost")
    client.force_login(user)

    def get() -> object:
        response = client.get(url)
        if response.status_code != 200:
            raise CommandError(f"GET {url} answered {response.status_code}")
        return response

    return get


def _serialize(contracts: Any) -> object:
    return ContractSerializer(contracts, many=True).data


def _buckets_in_python(as_of: date, *, by_book: bool) -> list[dict[str, Any]]:
    """The obvious first version: stream the open contracts and add them up in Python,
    then look up one price per bucket."""
    totals: dict[tuple[int, int, date], dict[str, Decimal]] = defaultdict(
        lambda: dict.fromkeys(("long_qty", "short_qty", "long_cost", "short_cost"), Decimal(0))
    )
    rows = Contract.objects.filter(status=Status.CONFIRMED).values_list(
        "book_id",
        "commodity_id",
        "delivery_month",
        "side",
        "quantity",
        "delivered_quantity",
        "price",
    )
    for book_id, commodity_id, month, side, quantity, delivered, price in rows.iterator(
        chunk_size=5000
    ):
        open_qty = max(quantity - delivered, Decimal(0))
        bucket = totals[(book_id if by_book else 0, commodity_id, month)]
        leg = "long" if side == Side.BUY else "short"
        bucket[f"{leg}_qty"] += open_qty
        bucket[f"{leg}_cost"] += open_qty * price
    result = []
    for (book_id, commodity_id, month), bucket in totals.items():
        if not bucket["long_qty"] and not bucket["short_qty"]:
            continue
        market = (
            MarketPrice.objects.filter(
                commodity_id=commodity_id, delivery_month=month, as_of__lte=as_of
            )
            .order_by("-as_of")
            .values_list("price", flat=True)
            .first()
        )
        net = bucket["long_qty"] - bucket["short_qty"]
        cost = bucket["long_cost"] - bucket["short_cost"]
        result.append(
            {
                "book_id": book_id,
                "commodity_id": commodity_id,
                "delivery_month": month,
                **bucket,
                "market_price": market,
                "mtm": None if market is None else round(market * net - cost, 2),
            }
        )
    return result


def _exposure_by_subquery() -> QuerySet[Counterparty]:
    """The first version of the report: the ORM inlines the subquery wherever the
    annotation is used, so it runs three times per counterparty."""
    per_counterparty = (
        Contract.objects.filter(counterparty=OuterRef("pk"), status=Status.CONFIRMED)
        .values("counterparty")
        .annotate(total=Sum(open_notional()))
        .values("total")
    )
    money = DecimalField(max_digits=19, decimal_places=2)
    return (
        Counterparty.objects.annotate(
            open_notional=Round(
                Coalesce(Subquery(per_counterparty, output_field=money), Value(Decimal(0))), 2
            )
        )
        .filter(open_notional__gt=0)
        .annotate(
            utilisation_pct=Round(
                F("open_notional") * 100 / NullIf(F("credit_limit"), Value(Decimal(0))), 1
            )
        )
        .order_by(F("utilisation_pct").desc(nulls_first=True), "name")
    )


def _snapshot_in_python(as_of: date) -> int:
    rows = _buckets_in_python(as_of, by_book=True)
    PositionSnapshot.objects.filter(as_of=as_of).delete()
    PositionSnapshot.objects.bulk_create(
        (
            PositionSnapshot(
                as_of=as_of,
                book_id=row["book_id"],
                commodity_id=row["commodity_id"],
                delivery_month=row["delivery_month"],
                long_qty=row["long_qty"],
                short_qty=row["short_qty"],
                long_cost=round(row["long_cost"], 2),
                short_cost=round(row["short_cost"], 2),
                market_price=row["market_price"],
                mtm=row["mtm"],
            )
            for row in rows
        ),
        batch_size=1000,
    )
    return len(rows)


def _dataset_summary() -> str:
    contracts = Contract.objects.aggregate(
        total=Count("id"), confirmed=Count("id", filter=Q(status=Status.CONFIRMED))
    )
    version = _fetch("SHOW server_version")[0][0]
    return (
        f"PostgreSQL {version}: {contracts['total']:,} contracts "
        f"({contracts['confirmed']:,} confirmed), {_count('deliveries'):,} deliveries, "
        f"{MarketPrice.objects.count():,} prices.\n"
    )


def _count(table: str) -> int:
    rows = _fetch(f"SELECT count(*) FROM {table}")  # noqa: S608 (constant table name)
    return int(rows[0][0])


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
