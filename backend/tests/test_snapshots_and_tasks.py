import logging
from datetime import date
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from grain_ctrm.refdata.models import Book, Commodity
from grain_ctrm.risk.models import PositionSnapshot
from grain_ctrm.risk.positions import position_buckets
from grain_ctrm.risk.snapshots import snapshot_positions
from grain_ctrm.risk.tasks import close_of_day
from grain_ctrm.trading.models import Contract, Side, Status
from grain_ctrm.trading.tasks import reconcile_delivered_quantities
from tests.factories import NOW, ContractFactory, DeliveryFactory, MarketPriceFactory

pytestmark = pytest.mark.django_db

AS_OF = date(2026, 11, 27)


@pytest.fixture
def positions(book: Book, other_book: Book, wheat: Commodity) -> None:
    ContractFactory.create(book=book, commodity=wheat, confirmed=True, quantity=1000, price=230)
    ContractFactory.create(
        book=book, commodity=wheat, confirmed=True, side=Side.SELL, quantity=400, price=245
    )
    ContractFactory.create(
        book=other_book, commodity=wheat, confirmed=True, quantity=300, price=228
    )
    MarketPriceFactory.create(commodity=wheat, as_of=AS_OF, price=Decimal("240.00"))


@pytest.mark.usefixtures("positions")
def test_snapshot_holds_the_live_positions_per_book() -> None:
    written = snapshot_positions(AS_OF)

    live = {
        (b["book_id"], b["delivery_month"]): (b["long_qty"], b["short_qty"], b["mtm"])
        for b in position_buckets(as_of=AS_OF, by_book=True)
    }
    stored = {
        (s.book_id, s.delivery_month): (s.long_qty, s.short_qty, s.mtm)
        for s in PositionSnapshot.objects.filter(as_of=AS_OF)
    }
    assert written == 2
    assert stored == live


@pytest.mark.usefixtures("positions")
def test_snapshot_can_be_rerun_and_drops_closed_buckets(other_book: Book) -> None:
    snapshot_positions(AS_OF)
    Contract.objects.filter(book=other_book).update(status=Status.CANCELLED, closed_at=NOW)

    assert snapshot_positions(AS_OF) == 1
    assert PositionSnapshot.objects.filter(as_of=AS_OF).count() == 1


def test_close_of_day_imports_prices_then_snapshots(book: Book, wheat: Commodity) -> None:
    ContractFactory.create(book=book, commodity=wheat, confirmed=True, quantity=1000, price=230)

    close_of_day.delay("2026-11-27")

    snapshot = PositionSnapshot.objects.get(as_of=AS_OF)
    assert snapshot.market_price is not None
    assert snapshot.mtm == (snapshot.market_price - 230) * 1000


@pytest.mark.usefixtures("positions")
def test_position_history_from_snapshots(
    trader_client: APIClient, risk_client: APIClient, wheat: Commodity
) -> None:
    snapshot_positions(AS_OF)
    snapshot_positions(date(2026, 11, 26))
    query = {"commodity": "WHEAT", "date_from": "2026-11-01", "date_to": "2026-11-30"}

    mine = trader_client.get("/api/v1/positions/history/", query).json()
    everything = risk_client.get("/api/v1/positions/history/", query).json()

    assert [p["as_of"] for p in mine] == ["2026-11-26", "2026-11-27"]
    assert mine[-1]["net_qty"] == "600.000"
    assert everything[-1]["net_qty"] == "900.000"


@pytest.mark.parametrize(
    ("query", "field"),
    [
        ({"date_from": "2026-11-30", "date_to": "2026-11-01"}, "date_to"),
        ({"date_from": "2025-01-01", "date_to": "2026-11-01"}, "date_to"),
        ({"date_from": "2026-11-01"}, "date_to"),
    ],
)
def test_position_history_limits_the_range(
    trader_client: APIClient, wheat: Commodity, query: dict[str, str], field: str
) -> None:
    response = trader_client.get("/api/v1/positions/history/", {"commodity": "WHEAT"} | query)

    assert response.status_code == 400
    assert field in response.json()


def test_reconciliation_finds_quantities_out_of_step(
    book: Book, caplog: pytest.LogCaptureFixture
) -> None:
    in_step = ContractFactory.create(book=book, confirmed=True, delivered_quantity=50)
    DeliveryFactory.create(contract=in_step, quantity=20)
    DeliveryFactory.create(contract=in_step, quantity=30)
    drifted = ContractFactory.create(book=book, confirmed=True, delivered_quantity=10)
    ContractFactory.create(book=book)

    with caplog.at_level(logging.ERROR):
        assert reconcile_delivered_quantities.delay().get() == 1

    [record] = caplog.records
    assert record.contract_id == drifted.pk  # type: ignore[attr-defined]
    assert record.deliveries_total == Decimal(0)  # type: ignore[attr-defined]


def test_exposure_ranks_counterparties_by_used_credit(risk_client: APIClient, book: Book) -> None:
    near = ContractFactory.create(book=book, confirmed=True, quantity=1000, price=Decimal("450.00"))
    near.counterparty.credit_limit = Decimal("500000.00")
    near.counterparty.save()
    ContractFactory.create(book=book, confirmed=True, quantity=100, price=Decimal("200.00"))
    ContractFactory.create(book=book, quantity=100)

    body = risk_client.get("/api/v1/exposure/").json()

    assert [(c["open_notional"], c["utilisation_pct"]) for c in body] == [
        ("450000.00", "90.0"),
        ("20000.00", "0.2"),
    ]


def test_exposure_shows_a_credit_line_cut_far_below_its_use(
    risk_client: APIClient, book: Book
) -> None:
    contract = ContractFactory.create(book=book, confirmed=True, quantity=100, price=200)
    contract.counterparty.credit_limit = Decimal("1.00")
    contract.counterparty.save()

    [row] = risk_client.get("/api/v1/exposure/").json()

    assert (row["open_notional"], row["utilisation_pct"]) == ("20000.00", "2000000.0")
