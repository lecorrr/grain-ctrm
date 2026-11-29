from datetime import date
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from typing import Any

import pytest
from django.db import connection, transaction
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from rest_framework.test import APIClient

from grain_ctrm.refdata.models import Book, Commodity
from grain_ctrm.risk.positions import position_buckets, position_buckets_sql
from grain_ctrm.trading.models import Contract, Side, Status
from tests.factories import NOW, CommodityFactory, ContractFactory, MarketPriceFactory

pytestmark = pytest.mark.django_db

AS_OF = date(2026, 11, 27)
DECEMBER = date(2026, 12, 1)
JANUARY = date(2027, 1, 1)


def contract(book: Book, commodity: Commodity, **terms: Any) -> Contract:
    return ContractFactory.create(book=book, commodity=commodity, confirmed=True, **terms)


def test_position_and_mtm_of_one_bucket(
    trader_client: APIClient, book: Book, wheat: Commodity
) -> None:
    contract(book, wheat, quantity=1000, delivered_quantity=400, price=Decimal("230.00"))
    contract(book, wheat, side=Side.SELL, quantity=500, price=Decimal("250.00"))
    MarketPriceFactory.create(commodity=wheat, delivery_month=DECEMBER, price=Decimal("240.00"))

    body = trader_client.get("/api/v1/positions/", {"as_of": "2026-11-27"}).json()

    # Bought 600 open at 230, sold 500 open at 250, market 240:
    # 600 x (240 - 230) + 500 x (250 - 240) = 11,000.
    assert body["rows"] == [
        {
            "commodity": "WHEAT",
            "delivery_month": "2026-12-01",
            "long_qty": "600.000",
            "short_qty": "500.000",
            "net_qty": "100.000",
            "avg_buy_price": "230.00",
            "avg_sell_price": "250.00",
            "market_price": "240.00",
            "mtm": "11000.00",
        }
    ]
    assert body["totals"] == {
        "long_qty": "600.000",
        "short_qty": "500.000",
        "net_qty": "100.000",
        "mtm": "11000.00",
        "unpriced_buckets": 0,
    }


def test_prices_published_after_the_date_are_ignored(book: Book, wheat: Commodity) -> None:
    contract(book, wheat, quantity=100, price=Decimal("230.00"))
    MarketPriceFactory.create(commodity=wheat, as_of=date(2026, 11, 20), price=Decimal("231.00"))
    MarketPriceFactory.create(commodity=wheat, as_of=date(2026, 11, 26), price=Decimal("235.00"))
    MarketPriceFactory.create(commodity=wheat, as_of=date(2026, 11, 28), price=Decimal("299.00"))

    [bucket] = position_buckets(as_of=AS_OF)

    assert bucket["market_price"] == Decimal("235.00")
    assert bucket["mtm"] == Decimal("500.00")


def test_unpriced_buckets_are_shown_but_left_out_of_the_mtm_total(
    trader_client: APIClient, book: Book, wheat: Commodity
) -> None:
    contract(book, wheat, quantity=100, price=Decimal("230.00"))
    contract(
        book,
        wheat,
        quantity=100,
        price=Decimal("230.00"),
        delivery_from=JANUARY,
        delivery_to=date(2027, 1, 31),
    )
    MarketPriceFactory.create(commodity=wheat, delivery_month=DECEMBER, price=Decimal("231.00"))

    body = trader_client.get("/api/v1/positions/", {"as_of": "2026-11-27"}).json()

    assert [(r["delivery_month"], r["mtm"]) for r in body["rows"]] == [
        ("2026-12-01", "100.00"),
        ("2027-01-01", None),
    ]
    assert body["totals"]["mtm"] == "100.00"
    assert body["totals"]["unpriced_buckets"] == 1


def test_only_open_tonnes_of_confirmed_contracts_count(book: Book, wheat: Commodity) -> None:
    ContractFactory.create(book=book, commodity=wheat, quantity=100)
    ContractFactory.create(book=book, commodity=wheat, status=Status.CANCELLED, closed_at=NOW)
    ContractFactory.create(
        book=book,
        commodity=wheat,
        status=Status.COMPLETED,
        confirmed_at=NOW,
        closed_at=NOW,
        quantity=100,
        delivered_quantity=100,
    )
    contract(book, wheat, quantity=100, delivered_quantity=104)
    contract(book, wheat, quantity=100, delivered_quantity=30)

    [bucket] = position_buckets(as_of=AS_OF)

    assert bucket["long_qty"] == Decimal(70)


def test_traders_see_positions_of_their_books_only(
    trader_client: APIClient, book: Book, other_book: Book, wheat: Commodity
) -> None:
    contract(book, wheat, quantity=100)
    contract(other_book, wheat, quantity=900)

    mine = trader_client.get("/api/v1/positions/", {"as_of": "2026-11-27"}).json()
    other = trader_client.get(
        "/api/v1/positions/", {"as_of": "2026-11-27", "book": str(other_book.pk)}
    ).json()

    assert mine["totals"]["long_qty"] == "100.000"
    assert other["rows"] == []


def test_book_id_no_book_can_have_gives_an_empty_report(
    risk_client: APIClient, book: Book, wheat: Commodity
) -> None:
    contract(book, wheat, quantity=100)

    response = risk_client.get("/api/v1/positions/", {"book": str(2**63)})

    assert response.status_code == 200
    assert response.json()["rows"] == []


def test_risk_manager_sees_every_book_or_one(
    risk_client: APIClient, book: Book, other_book: Book, wheat: Commodity
) -> None:
    contract(book, wheat, quantity=100)
    contract(other_book, wheat, quantity=900)

    everything = risk_client.get("/api/v1/positions/", {"as_of": "2026-11-27"}).json()
    one_book = risk_client.get(
        "/api/v1/positions/", {"as_of": "2026-11-27", "book": str(other_book.pk)}
    ).json()

    assert everything["totals"]["long_qty"] == "1000.000"
    assert one_book["totals"]["long_qty"] == "900.000"


def test_positions_filter_by_commodity(
    risk_client: APIClient, book: Book, wheat: Commodity
) -> None:
    contract(book, wheat, quantity=100)
    contract(book, CommodityFactory.create(code="CORN"), quantity=300)

    body = risk_client.get("/api/v1/positions/", {"as_of": "2026-11-27", "commodity": "CORN"})

    assert [r["commodity"] for r in body.json()["rows"]] == ["CORN"]


def test_position_query_is_one_statement(
    book: Book, wheat: Commodity, django_assert_num_queries: Any
) -> None:
    for month in (DECEMBER, JANUARY):
        contract(book, wheat, delivery_from=month, delivery_to=month.replace(day=28))
        MarketPriceFactory.create(commodity=wheat, delivery_month=month)

    with django_assert_num_queries(1):
        assert len(list(position_buckets(as_of=AS_OF))) == 2


contract_terms = st.fixed_dictionaries(
    {
        "side": st.sampled_from([Side.BUY, Side.SELL]),
        "quantity": st.decimals(min_value=Decimal("0.001"), max_value=Decimal(50000), places=3),
        "delivered_share": st.decimals(min_value=Decimal(0), max_value=Decimal("1.05"), places=3),
        "price": st.decimals(min_value=Decimal("0.01"), max_value=Decimal(900), places=2),
        "january": st.booleans(),
    }
)


def mtm_contract_by_contract(
    terms: list[dict[str, Any]], prices: dict[date, Decimal]
) -> dict[date, Decimal]:
    expected: dict[date, Decimal] = {}
    for t in terms:
        month = JANUARY if t["january"] else DECEMBER
        open_qty = max(t["quantity"] - t["delivered"], Decimal(0))
        sign = 1 if t["side"] == Side.BUY else -1
        value = sign * open_qty * (prices[month] - t["price"])
        expected[month] = expected.get(month, Decimal(0)) + value
    return {m: v.quantize(Decimal("0.01"), ROUND_HALF_UP) for m, v in expected.items()}


@settings(
    max_examples=40,
    deadline=None,
    # Fixtures are shared by all examples; each example rolls its own rows back.
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(
    terms=st.lists(contract_terms, min_size=1, max_size=8),
    december=st.decimals(min_value=Decimal("0.01"), max_value=Decimal(900), places=2),
    january=st.decimals(min_value=Decimal("0.01"), max_value=Decimal(900), places=2),
)
def test_bucket_mtm_equals_the_sum_of_contract_valuations(
    book: Book,
    wheat: Commodity,
    terms: list[dict[str, Any]],
    december: Decimal,
    january: Decimal,
) -> None:
    prices = {DECEMBER: december, JANUARY: january}
    with transaction.atomic():
        for t in terms:
            # Rounded down, so the delivered tonnes never exceed the 5% tolerance.
            t["delivered"] = (t["quantity"] * t["delivered_share"]).quantize(
                Decimal("0.001"), ROUND_DOWN
            )
            month = JANUARY if t["january"] else DECEMBER
            contract(
                book,
                wheat,
                side=t["side"],
                quantity=t["quantity"],
                delivered_quantity=t["delivered"],
                price=t["price"],
                delivery_from=month,
                delivery_to=month,
            )
        for month, price in prices.items():
            MarketPriceFactory.create(commodity=wheat, delivery_month=month, price=price)

        actual = {b["delivery_month"]: b["mtm"] for b in position_buckets(as_of=AS_OF)}
        transaction.set_rollback(True)

    expected = mtm_contract_by_contract(terms, prices)
    open_months = {
        JANUARY if t["january"] else DECEMBER for t in terms if t["delivered"] < t["quantity"]
    }
    assert actual == {m: v for m, v in expected.items() if m in open_months}


def test_market_price_is_looked_up_once_per_bucket_not_per_contract(
    book: Book, wheat: Commodity
) -> None:
    for _ in range(5):
        contract(book, wheat, quantity=100)
    MarketPriceFactory.create(commodity=wheat, delivery_month=DECEMBER)
    sql, params = position_buckets_sql(as_of=AS_OF)

    with connection.cursor() as cursor:
        cursor.execute(f"EXPLAIN (ANALYZE, FORMAT JSON) {sql}", params)
        [[plan]] = cursor.fetchall()

    price_scans = [
        n for n in plan_nodes(plan[0]["Plan"]) if n.get("Relation Name") == "market_prices"
    ]
    assert [n["Actual Loops"] for n in price_scans] == [1]


def plan_nodes(node: dict[str, Any]) -> list[dict[str, Any]]:
    return [node, *(n for child in node.get("Plans", []) for n in plan_nodes(child))]
