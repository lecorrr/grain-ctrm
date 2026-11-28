"""Real concurrent transactions against PostgreSQL, one connection per thread.

Each test holds the first transaction inside its critical section until the second one
has had time to reach the same point. With the row lock in place the second waits for
the first to commit; without it, both would decide on the same stale numbers.
"""

import contextlib
import threading
from collections.abc import Callable, Iterator
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from django.db import connection

from grain_ctrm.accounts.models import User
from grain_ctrm.accounts.roles import TRADERS
from grain_ctrm.trading import services
from grain_ctrm.trading.models import Contract, Delivery, Status
from tests.factories import NOW, BookFactory, ContractFactory, CounterpartyFactory, UserFactory

pytestmark = pytest.mark.django_db(transaction=True)

# How long a transaction inside the critical section waits for the other one to arrive.
ARRIVAL_WAIT_S = 0.5


@pytest.fixture
def trader_in_book() -> tuple[User, Any]:
    trader = UserFactory.create(roles=[TRADERS])
    return trader, BookFactory.create(traders=[trader])


@pytest.fixture
def held_critical_section(monkeypatch: pytest.MonkeyPatch) -> Callable[[str], None]:
    """Make `services.<name>` wait inside the transaction for the other thread."""

    def hold(name: str) -> None:
        barrier = threading.Barrier(2, timeout=ARRIVAL_WAIT_S)
        original = getattr(services, name)

        def waiting(*args: Any, **kwargs: Any) -> Any:
            result = original(*args, **kwargs)
            # A broken barrier means the other transaction is blocked on our lock, as it
            # should be.
            with contextlib.suppress(threading.BrokenBarrierError):
                barrier.wait()
            return result

        monkeypatch.setattr(services, name, waiting)

    return hold


def run_together(*calls: Callable[[], object]) -> Iterator[BaseException | None]:
    outcomes: list[BaseException | None] = [None] * len(calls)
    start = threading.Barrier(len(calls))

    def run(index: int, call: Callable[[], object]) -> None:
        try:
            start.wait()
            call()
        except Exception as exc:  # noqa: BLE001 (collected and asserted by the test)
            outcomes[index] = exc
        finally:
            connection.close()

    threads = [threading.Thread(target=run, args=(i, c)) for i, c in enumerate(calls)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
        assert not thread.is_alive(), "a transaction never finished"
    return iter(outcomes)


def test_two_confirmations_cannot_share_the_last_credit(
    trader_in_book: tuple[User, Any], held_critical_section: Callable[[str], None]
) -> None:
    trader, book = trader_in_book
    counterparty = CounterpartyFactory.create(credit_limit=Decimal("500000.00"))
    drafts = [
        ContractFactory.create(
            book=book, counterparty=counterparty, quantity=Decimal(1200), price=Decimal(250)
        )
        for _ in range(2)
    ]
    held_critical_section("open_notional_of")

    outcomes = list(
        run_together(
            *(
                lambda pk=d.pk: services.confirm_contract(user=trader, contract_id=pk, now=NOW)
                for d in drafts
            )
        )
    )

    refused = [o for o in outcomes if o is not None]
    assert len(refused) == 1
    assert isinstance(refused[0], services.CreditLimitExceededError)
    assert Contract.objects.filter(status=Status.CONFIRMED).count() == 1


def test_two_deliveries_cannot_both_use_the_last_tolerance(
    trader_in_book: tuple[User, Any], held_critical_section: Callable[[str], None]
) -> None:
    trader, book = trader_in_book
    contract = ContractFactory.create(
        book=book,
        confirmed=True,
        quantity=Decimal(1000),
        delivered_quantity=Decimal(1000),
    )
    held_critical_section("_ensure_can_trade")

    def deliver(ticket: str) -> Callable[[], object]:
        return lambda: services.record_delivery(
            user=trader,
            contract_id=contract.pk,
            ticket_number=ticket,
            delivered_on=date(2026, 11, 20),
            quantity=Decimal(40),
        )

    outcomes = list(run_together(deliver("W-1"), deliver("W-2")))

    refused = [o for o in outcomes if o is not None]
    assert len(refused) == 1
    assert isinstance(refused[0], services.OverDeliveryError)
    contract.refresh_from_db()
    assert contract.delivered_quantity == Decimal(1040)
    assert Delivery.objects.filter(contract=contract).count() == 1
