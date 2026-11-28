from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import factory
from django.contrib.auth.models import Group

from grain_ctrm.accounts.models import User
from grain_ctrm.market.models import MarketPrice, Source
from grain_ctrm.refdata.models import Book, Commodity, Counterparty
from grain_ctrm.trading.models import Contract, Delivery, Incoterm, Side, Status

PASSWORD = "correct-horse-battery-staple"
NOW = datetime(2026, 11, 27, 9, 30, tzinfo=UTC)


def letters(n: int) -> str:
    """0 -> A, 25 -> Z, 26 -> BA: codes that match ^[A-Z]+$."""
    text = ""
    while True:
        n, digit = divmod(n, 26)
        text = chr(ord("A") + digit) + text
        if n == 0:
            return text


def _assign_roles(user: User, create: bool, extracted: list[str] | None, **kwargs: Any) -> None:
    if create and extracted:
        user.groups.set(Group.objects.filter(name__in=extracted))


def _assign_traders(book: Book, create: bool, extracted: list[User] | None, **kwargs: Any) -> None:
    if create and extracted:
        book.traders.set(extracted)


class UserFactory(factory.django.DjangoModelFactory[User]):
    class Meta:
        model = User
        skip_postgeneration_save = True

    username = factory.Sequence(lambda n: f"user{n}")
    password = factory.django.Password(PASSWORD)
    roles = factory.PostGeneration(_assign_roles)


class CommodityFactory(factory.django.DjangoModelFactory[Commodity]):
    class Meta:
        model = Commodity
        django_get_or_create = ("code",)

    code = factory.Sequence(lambda n: f"COM{letters(n)}")
    name = factory.LazyAttribute(lambda o: o.code.title())


class CounterpartyFactory(factory.django.DjangoModelFactory[Counterparty]):
    class Meta:
        model = Counterparty

    name = factory.Sequence(lambda n: f"Counterparty {n}")
    country = "UA"
    credit_limit = Decimal("10000000.00")


class BookFactory(factory.django.DjangoModelFactory[Book]):
    class Meta:
        model = Book
        skip_postgeneration_save = True

    name = factory.Sequence(lambda n: f"Book {n}")
    traders = factory.PostGeneration(_assign_traders)


class ContractFactory(factory.django.DjangoModelFactory[Contract]):
    class Meta:
        model = Contract

    class Params:
        confirmed = factory.Trait(status=Status.CONFIRMED, confirmed_at=NOW)

    side = Side.BUY
    status = Status.DRAFT
    book = factory.SubFactory(BookFactory)
    counterparty = factory.SubFactory(CounterpartyFactory)
    commodity = factory.SubFactory(CommodityFactory)
    quantity = Decimal("1000.000")
    tolerance_pct = Decimal("5.00")
    price = Decimal("230.00")
    incoterm = Incoterm.CPT
    delivery_from = date(2026, 12, 1)
    delivery_to = date(2026, 12, 31)
    created_by = factory.SubFactory(UserFactory)


class DeliveryFactory(factory.django.DjangoModelFactory[Delivery]):
    class Meta:
        model = Delivery

    contract = factory.SubFactory(ContractFactory, confirmed=True)
    ticket_number = factory.Sequence(lambda n: f"T-{n:05d}")
    delivered_on = date(2026, 11, 20)
    quantity = Decimal("25.000")
    created_by = factory.SubFactory(UserFactory)


class MarketPriceFactory(factory.django.DjangoModelFactory[MarketPrice]):
    class Meta:
        model = MarketPrice

    commodity = factory.SubFactory(CommodityFactory)
    delivery_month = date(2026, 12, 1)
    as_of = date(2026, 11, 27)
    price = Decimal("240.00")
    source = Source.SYNTHETIC
