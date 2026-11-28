"""Load a production-sized dataset for performance work, through COPY.

Run it against a database of its own: it refuses to touch one that already has contracts.
The same seed and date always produce the same rows.
"""

import random
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_DOWN, Decimal
from typing import Any

from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import connection, transaction

from grain_ctrm.accounts.models import User
from grain_ctrm.accounts.roles import RISK_MANAGERS, TRADERS
from grain_ctrm.demo.management.commands.seed_demo import COMMODITIES, business_days
from grain_ctrm.market.providers import SyntheticProvider
from grain_ctrm.refdata.models import Book, Commodity, Counterparty
from grain_ctrm.trading.models import Contract, Incoterm, Status

DEFAULT_AS_OF = date(2026, 11, 27)
BOOKS = [
    ("Export wheat 1", ["WHEAT"]),
    ("Export wheat 2", ["WHEAT"]),
    ("Domestic wheat", ["WHEAT"]),
    ("Feed corn", ["CORN"]),
    ("Export corn", ["CORN"]),
    ("Barley", ["BARLEY"]),
    ("Sunflower 1", ["SUNSEED"]),
    ("Sunflower 2", ["SUNSEED"]),
    ("Rapeseed", ["RAPESEED"]),
    ("Soybeans", ["SOYBEAN"]),
]
COMMODITY_WEIGHTS = {
    "WHEAT": 35,
    "CORN": 25,
    "BARLEY": 10,
    "SUNSEED": 15,
    "RAPESEED": 10,
    "SOYBEAN": 5,
}
COUNTERPARTY_COUNT = 400
TRADER_COUNT = 20
KG = Decimal("0.001")

CONTRACT_COLUMNS = (
    "id, side, status, book_id, counterparty_id, commodity_id, quantity, tolerance_pct, price, "
    "incoterm, delivery_from, delivery_to, delivered_quantity, created_by_id, created_at, "
    "confirmed_at, closed_at"
)
DELIVERY_COLUMNS = "contract_id, ticket_number, delivered_on, quantity, created_by_id, created_at"


@dataclass(frozen=True)
class Reference:
    traders: list[int]
    books_by_commodity: dict[str, list[int]]
    counterparties: list[int]
    commodities: dict[str, int]


class Command(BaseCommand):
    help = "Load a production-sized dataset (contracts, deliveries, prices) into an empty database."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--contracts", type=int, default=300_000)
        parser.add_argument("--as-of", type=date.fromisoformat, default=DEFAULT_AS_OF)
        parser.add_argument("--seed", type=int, default=42)

    def handle(self, *args: Any, **options: Any) -> None:
        count: int = options["contracts"]
        if count < 1:
            raise CommandError("--contracts must be at least 1")
        if Contract.objects.exists():
            raise CommandError(
                "This database already has contracts. Load volume data into an empty database."
            )
        as_of: date = options["as_of"]
        started = time.perf_counter()
        with transaction.atomic():
            reference = self._reference_data()
            generator = _Generator(random.Random(options["seed"]), reference, as_of)
            contracts, deliveries = self._copy_trading(generator, count)
            prices = self._copy_prices(reference, as_of)
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT setval(pg_get_serial_sequence('contracts', 'id'), %s)", [count]
                )
        with connection.cursor() as cursor:
            # Bulk-loaded pages are not in the visibility map until vacuumed, and index-only
            # scans fall back to reading the table until they are.
            cursor.execute("VACUUM (ANALYZE) contracts, deliveries, market_prices")
        self.stdout.write(
            f"Loaded {contracts:,} contracts, {deliveries:,} deliveries and {prices:,} prices "
            f"as of {as_of} in {time.perf_counter() - started:.0f} s."
        )

    def _reference_data(self) -> Reference:
        traders = []
        for n in range(TRADER_COUNT):
            user = User.objects.create(username=f"volume-trader-{n:02d}")
            user.groups.add(Group.objects.get(name=TRADERS))
            traders.append(user.pk)
        User.objects.create(username="volume-risk").groups.add(
            Group.objects.get(name=RISK_MANAGERS)
        )
        commodities = {
            code: Commodity.objects.get_or_create(code=code, defaults={"name": name})[0].pk
            for code, name in COMMODITIES.items()
        }
        books_by_commodity: dict[str, list[int]] = {code: [] for code in commodities}
        for index, (name, codes) in enumerate(BOOKS):
            book = Book.objects.create(name=name)
            book.traders.set(traders[index * 2 : index * 2 + 2])
            for code in codes:
                books_by_commodity[code].append(book.pk)
        counterparties = Counterparty.objects.bulk_create(
            Counterparty(
                name=f"Counterparty {n:04d}",
                country="UA",
                credit_limit=Decimal(50_000_000),
            )
            for n in range(COUNTERPARTY_COUNT)
        )
        return Reference(traders, books_by_commodity, [c.pk for c in counterparties], commodities)

    def _copy_trading(self, generator: "_Generator", count: int) -> tuple[int, int]:
        deliveries: list[tuple[Any, ...]] = []
        with connection.cursor() as cursor:
            with cursor.copy(f"COPY contracts ({CONTRACT_COLUMNS}) FROM STDIN") as copy:
                for contract_id in range(1, count + 1):
                    row, contract_deliveries = generator.contract(contract_id)
                    copy.write_row(row)
                    deliveries.extend(contract_deliveries)
            with cursor.copy(f"COPY deliveries ({DELIVERY_COLUMNS}) FROM STDIN") as copy:
                for delivery in deliveries:
                    copy.write_row(delivery)
        return count, len(deliveries)

    def _copy_prices(self, reference: Reference, as_of: date) -> int:
        provider = SyntheticProvider()
        written = 0
        with connection.cursor() as cursor:
            columns = "commodity_id, delivery_month, as_of, price, source"
            with cursor.copy(f"COPY market_prices ({columns}) FROM STDIN") as copy:
                for day in business_days(as_of - timedelta(days=3 * 365), as_of):
                    for point in provider.fetch(day, reference.commodities.keys()):
                        commodity_id = reference.commodities[point.commodity_code]
                        copy.write_row(
                            (commodity_id, point.delivery_month, day, point.price, "synthetic")
                        )
                        written += 1
        return written


class _Generator:
    """Contracts spread over two years back and one year forward, in realistic states."""

    def __init__(self, rng: random.Random, reference: Reference, as_of: date) -> None:
        self.rng = rng
        self.reference = reference
        self.as_of = as_of
        self.codes = list(COMMODITY_WEIGHTS)
        self.weights = list(COMMODITY_WEIGHTS.values())

    def contract(self, contract_id: int) -> tuple[tuple[Any, ...], list[tuple[Any, ...]]]:
        rng = self.rng
        code = rng.choices(self.codes, self.weights)[0]
        delivery_from = self.as_of + timedelta(days=rng.randint(-730, 365))
        delivery_to = delivery_from + timedelta(days=rng.randint(14, 60))
        quantity = Decimal(round(min(max(rng.lognormvariate(7.2, 0.8), 50), 30_000), -1))
        tolerance = Decimal(rng.choices(["5.00", "2.00", "10.00"], [80, 10, 10])[0])
        base = SyntheticProvider.BASE_PRICES[code]
        price = (base * Decimal(str(round(rng.uniform(0.85, 1.15), 4)))).quantize(Decimal("0.01"))
        status = self._status(delivery_from, delivery_to)
        trader = rng.choice(self.reference.traders)
        created_at = _at(delivery_from - timedelta(days=rng.randint(30, 180)))
        confirmed_at: datetime | None = created_at + timedelta(days=1)
        if status == Status.DRAFT or (status == Status.CANCELLED and rng.random() < 0.5):
            confirmed_at = None
        closed_at = None
        if status == Status.COMPLETED:
            closed_at = _at(min(delivery_to + timedelta(days=rng.randint(1, 20)), self.as_of))
        elif status == Status.CANCELLED:
            closed_at = created_at + timedelta(days=rng.randint(1, 30))
        delivered = self._delivered(status, quantity, tolerance, delivery_from)
        row = (
            contract_id,
            "buy" if rng.random() < 0.55 else "sell",
            status,
            rng.choice(self.reference.books_by_commodity[code]),
            rng.choice(self.reference.counterparties),
            self.reference.commodities[code],
            quantity,
            tolerance,
            price,
            rng.choice(Incoterm.values),
            delivery_from,
            delivery_to,
            delivered,
            trader,
            created_at,
            confirmed_at,
            closed_at,
        )
        dates = (delivery_from, min(delivery_to, self.as_of))
        return row, list(self._deliveries(contract_id, delivered, dates, trader))

    def _status(self, delivery_from: date, delivery_to: date) -> Status:
        if delivery_to < self.as_of - timedelta(days=30):
            options, weights = ["completed", "cancelled", "confirmed"], [85, 5, 10]
        elif delivery_from <= self.as_of + timedelta(days=30):
            options, weights = ["confirmed", "draft", "cancelled", "completed"], [80, 8, 5, 7]
        else:
            options, weights = ["confirmed", "draft", "cancelled"], [70, 25, 5]
        status = Status(self.rng.choices(options, weights)[0])
        if status == Status.COMPLETED and delivery_from > self.as_of:
            return Status.CONFIRMED  # nothing can have been delivered yet
        return status

    def _delivered(
        self, status: Status, quantity: Decimal, tolerance: Decimal, delivery_from: date
    ) -> Decimal:
        if status == Status.COMPLETED:
            spread = float(tolerance) / 100
            share = self.rng.uniform(1 - spread * 0.9, 1 + spread * 0.9)
        elif status == Status.CONFIRMED and delivery_from <= self.as_of:
            share = self.rng.uniform(0, 1)
        else:
            return Decimal(0)
        return (quantity * Decimal(str(round(share, 4)))).quantize(KG, ROUND_DOWN)

    def _deliveries(
        self, contract_id: int, delivered: Decimal, dates: tuple[date, date], trader: int
    ) -> Iterator[tuple[Any, ...]]:
        total_kg = int(delivered * 1000)
        if total_kg == 0:
            return
        parts = min(self.rng.randint(2, 9), total_kg)
        cuts = sorted(self.rng.sample(range(1, total_kg), parts - 1)) if parts > 1 else []
        first, last = dates
        span = max((last - first).days, 0)
        for number, (low, high) in enumerate(zip([0, *cuts], [*cuts, total_kg], strict=True)):
            day = first + timedelta(days=self.rng.randint(0, span))
            yield (
                contract_id,
                f"T{contract_id}-{number + 1}",
                day,
                Decimal(high - low) * KG,
                trader,
                _at(day),
            )


def _at(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, 8, 0, tzinfo=UTC)
