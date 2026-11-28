import logging
import random
import secrets
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandParser
from django.db import transaction
from django.utils import timezone

from grain_ctrm.accounts.models import User
from grain_ctrm.accounts.roles import RISK_MANAGERS, TRADERS
from grain_ctrm.market.providers import SyntheticProvider, add_months
from grain_ctrm.market.services import import_prices
from grain_ctrm.refdata.models import Book, Commodity, Counterparty
from grain_ctrm.risk.snapshots import snapshot_positions
from grain_ctrm.trading import services
from grain_ctrm.trading.models import Contract, Incoterm, Side

COMMODITIES = {
    "WHEAT": "Milling wheat",
    "CORN": "Feed corn",
    "BARLEY": "Feed barley",
    "SUNSEED": "Sunflower seeds",
    "RAPESEED": "Rapeseed",
    "SOYBEAN": "Soybeans",
}
# Made-up names; any likeness to a real company is accidental.
COUNTERPARTIES = [
    ("Steppe Harvest Farm", "UA", 4_000_000),
    ("Golden Ear Agro", "UA", 6_000_000),
    ("Riverbend Grain", "UA", 3_000_000),
    ("Northfield Cooperative", "UA", 2_500_000),
    ("Sunrise Oilseeds", "UA", 5_000_000),
    ("Blue Delta Terminal", "UA", 8_000_000),
    ("Anatolia Flour Mills", "TR", 9_000_000),
    ("Nile Valley Milling", "EG", 7_000_000),
    ("Baltic Feed Partners", "PL", 4_500_000),
    ("Lowlands Crushing", "NL", 10_000_000),
    ("Danube Agri Trade", "RO", 3_500_000),
    ("Harbour Grain Export", "UA", 25_000_000),
]
BOOKS = {"Export wheat": "trader", "Feed grains": "trader", "Oilseeds": "trader2"}
BOOK_COMMODITIES = {
    "Export wheat": ["WHEAT"],
    "Feed grains": ["CORN", "BARLEY"],
    "Oilseeds": ["SUNSEED", "RAPESEED", "SOYBEAN"],
}
USERS = {"trader": TRADERS, "trader2": TRADERS, "risk": RISK_MANAGERS}


@dataclass(frozen=True)
class _Desk:
    users: dict[str, User]
    books: dict[str, Book]
    commodities: dict[str, Commodity]
    counterparties: list[Counterparty]


class Command(BaseCommand):
    help = "Create demo users, reference data, contracts, deliveries, prices and snapshots."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--password", help="Password for the demo users; a random one is printed if omitted"
        )
        parser.add_argument(
            "--as-of",
            type=date.fromisoformat,
            help="Business date the demo is built around (default: today in Kyiv)",
        )
        parser.add_argument("--seed", type=int, default=7, help="Random seed (default: 7)")

    def handle(self, *args: Any, **options: Any) -> None:
        # One "prices imported" line per day would bury the summary.
        logging.getLogger("grain_ctrm.market").setLevel(logging.WARNING)
        as_of: date = options["as_of"] or timezone.localdate()
        password: str = options["password"] or secrets.token_urlsafe(12)
        rng = random.Random(options["seed"])

        with transaction.atomic():
            users = self._users(password)
            desk = _Desk(
                users=users,
                books=self._books(users),
                commodities=self._commodities(),
                counterparties=self._counterparties(),
            )
        self._prices(as_of)
        if Contract.objects.exists():
            self.stdout.write("Contracts already exist; left them as they are.")
        else:
            self._contracts(rng, as_of, desk)
        self._snapshots(as_of)

        self.stdout.write(self.style.SUCCESS(f"Demo data ready as of {as_of}."))
        self.stdout.write(f"Users: {', '.join(USERS)}; password: {password}")

    def _users(self, password: str) -> dict[str, User]:
        users = {}
        for username, role in USERS.items():
            user, _ = User.objects.get_or_create(username=username)
            user.set_password(password)
            user.save(update_fields=["password"])
            user.groups.set([Group.objects.get(name=role)])
            users[username] = user
        return users

    def _commodities(self) -> dict[str, Commodity]:
        return {
            code: Commodity.objects.update_or_create(code=code, defaults={"name": name})[0]
            for code, name in COMMODITIES.items()
        }

    def _counterparties(self) -> list[Counterparty]:
        return [
            Counterparty.objects.update_or_create(
                name=name, defaults={"country": country, "credit_limit": Decimal(limit)}
            )[0]
            for name, country, limit in COUNTERPARTIES
        ]

    def _books(self, users: dict[str, User]) -> dict[str, Book]:
        books = {}
        for name, trader in BOOKS.items():
            book, _ = Book.objects.get_or_create(name=name)
            book.traders.add(users[trader])
            books[name] = book
        return books

    def _prices(self, as_of: date) -> None:
        provider = SyntheticProvider()
        for day in business_days(as_of - timedelta(days=120), as_of):
            import_prices(day, provider)

    def _contracts(self, rng: random.Random, as_of: date, desk: "_Desk") -> None:
        now = timezone.make_aware(datetime.combine(as_of, time(10, 0)))
        base_prices = SyntheticProvider.BASE_PRICES
        for book_name, codes in BOOK_COMMODITIES.items():
            book = desk.books[book_name]
            trader = desk.users[BOOKS[book_name]]
            for index in range(40):
                code = rng.choice(codes)
                month = add_months(as_of.replace(day=1), rng.randint(-2, 8))
                terms = services.ContractTerms(
                    side=Side.BUY if index % 3 else Side.SELL,
                    book=book,
                    counterparty=rng.choice(desk.counterparties),
                    commodity=desk.commodities[code],
                    quantity=Decimal(rng.randrange(200, 3000, 50)),
                    price=(base_prices[code] * Decimal(rng.uniform(0.92, 1.08))).quantize(
                        Decimal("0.01")
                    ),
                    incoterm=rng.choice([Incoterm.CPT, Incoterm.FCA, Incoterm.FOB, Incoterm.EXW]),
                    delivery_from=month,
                    delivery_to=add_months(month, 1) - timedelta(days=1),
                )
                contract = services.create_contract(user=trader, terms=terms)
                if index % 8 == 0:
                    continue  # a few drafts
                try:
                    services.confirm_contract(user=trader, contract_id=contract.pk, now=now)
                except services.CreditLimitExceededError:
                    continue  # stays a draft, as it would on the desk
                if month <= as_of:
                    self._deliver(rng, trader, contract, as_of, now)

    def _deliver(
        self, rng: random.Random, trader: User, contract: Contract, as_of: date, now: datetime
    ) -> None:
        share = Decimal(rng.choice(["0.3", "0.6", "0.97", "1.02"]))
        target = (contract.quantity * share).quantize(Decimal("0.001"))
        trucks = max(1, int(target // 250))
        last_day = min(contract.delivery_to, as_of)
        for truck in range(trucks):
            services.record_delivery(
                user=trader,
                contract_id=contract.pk,
                ticket_number=f"W-{contract.pk:05d}-{truck + 1:02d}",
                delivered_on=min(contract.delivery_from + timedelta(days=truck), last_day),
                quantity=(target / trucks).quantize(Decimal("0.001")),
            )
        if share >= 1:
            services.complete_contract(user=trader, contract_id=contract.pk, now=now)

    def _snapshots(self, as_of: date) -> None:
        for day in business_days(as_of - timedelta(days=60), as_of):
            snapshot_positions(day)


def business_days(first: date, last: date) -> list[date]:
    days = (first + timedelta(days=n) for n in range((last - first).days + 1))
    return [day for day in days if day.weekday() < 5]
