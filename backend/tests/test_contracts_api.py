from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from grain_ctrm.accounts.models import User
from grain_ctrm.refdata.models import Book, Commodity, Counterparty
from grain_ctrm.trading.models import Contract, Status
from tests.factories import CommodityFactory, ContractFactory, CounterpartyFactory

pytestmark = pytest.mark.django_db

Payload = Callable[..., dict[str, Any]]


@pytest.fixture
def new_contract(book: Book, counterparty: Counterparty, wheat: Commodity) -> Payload:
    def payload(**overrides: Any) -> dict[str, Any]:
        return {
            "side": "buy",
            "book": book.pk,
            "counterparty": counterparty.pk,
            "commodity": "WHEAT",
            "quantity": "1500.000",
            "price": "231.50",
            "incoterm": "CPT",
            "delivery_from": "2026-12-05",
            "delivery_to": "2026-12-31",
        } | overrides

    return payload


def test_create_contract_as_draft(trader_client: APIClient, new_contract: Payload) -> None:
    response = trader_client.post("/api/v1/contracts/", new_contract())

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "draft"
    assert body["reference"] == f"P-{body['id']:06d}"
    assert body["delivery_month"] == "2026-12-01"
    assert body["tolerance_pct"] == "5.00"
    assert body["open_quantity"] == "1500.000"
    assert body["min_quantity"] == "1425.000"
    assert body["max_quantity"] == "1575.000"
    assert body["commodity"] == {"id": body["commodity"]["id"], "code": "WHEAT"}


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"quantity": "0"}, "quantity"),
        ({"quantity": "-5"}, "quantity"),
        ({"quantity": "10.0005"}, "quantity"),
        ({"quantity": "10000000.001"}, "quantity"),
        ({"price": "0"}, "price"),
        ({"price": "230.123"}, "price"),
        ({"price": "100000.01"}, "price"),
        ({"tolerance_pct": "10.01"}, "tolerance_pct"),
        ({"incoterm": "XYZ"}, "incoterm"),
        ({"side": "hold"}, "side"),
        ({"commodity": "GOLD"}, "commodity"),
        ({"commodity": "WH\x00EAT"}, "commodity"),
        ({"delivery_to": "2026-12-04"}, "delivery_to"),
        ({"delivery_from": "not-a-date"}, "delivery_from"),
    ],
)
def test_create_rejects_invalid_terms(
    trader_client: APIClient, new_contract: Payload, overrides: dict[str, str], field: str
) -> None:
    response = trader_client.post("/api/v1/contracts/", new_contract(**overrides))

    assert response.status_code == 400
    assert field in response.json()


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("quantity", "20000000", "At most 10,000,000 t in one contract."),
        ("price", "231000", "At most 100,000 USD per tonne."),
    ],
)
def test_terms_above_the_limits_say_what_the_limit_is(
    trader_client: APIClient, new_contract: Payload, field: str, value: str, message: str
) -> None:
    response = trader_client.post("/api/v1/contracts/", new_contract(**{field: value}))

    assert response.json() == {field: [message]}


def test_contract_on_the_largest_terms_shows_in_every_report(
    trader_client: APIClient,
    risk_client: APIClient,
    new_contract: Payload,
    counterparty: Counterparty,
) -> None:
    counterparty.credit_limit = Decimal("1000000000000.00")
    counterparty.save()
    largest = new_contract(quantity="10000000.000", tolerance_pct="10.00", price="100000.00")

    contract = trader_client.post("/api/v1/contracts/", largest).json()
    confirmed = trader_client.post(f"/api/v1/contracts/{contract['id']}/confirm/")

    assert confirmed.status_code == 200
    assert confirmed.json()["max_quantity"] == "11000000.000"
    detail = f"/api/v1/contracts/{contract['id']}/"
    for path in ["/api/v1/contracts/", detail, "/api/v1/positions/"]:
        assert trader_client.get(path).status_code == 200
    [exposure] = risk_client.get("/api/v1/exposure/").json()
    assert (exposure["open_notional"], exposure["utilisation_pct"]) == ("1000000000000.00", "100.0")


def test_create_in_a_book_the_trader_cannot_see_is_rejected_as_unknown(
    trader_client: APIClient, new_contract: Payload, other_book: Book
) -> None:
    response = trader_client.post("/api/v1/contracts/", new_contract(book=other_book.pk))

    assert response.status_code == 400
    assert "book" in response.json()


def test_create_with_an_inactive_counterparty_is_rejected(
    trader_client: APIClient, new_contract: Payload
) -> None:
    inactive = CounterpartyFactory.create(is_active=False)

    response = trader_client.post("/api/v1/contracts/", new_contract(counterparty=inactive.pk))

    assert response.status_code == 400
    assert "counterparty" in response.json()


def test_risk_manager_cannot_create(
    risk_client: APIClient, new_contract: Payload, book: Book
) -> None:
    assert risk_client.post("/api/v1/contracts/", new_contract()).status_code == 403


def test_edit_a_draft(trader_client: APIClient, book: Book) -> None:
    contract = ContractFactory.create(book=book)

    response = trader_client.patch(
        f"/api/v1/contracts/{contract.pk}/",
        {"price": "228.00", "delivery_from": "2027-01-10", "delivery_to": "2027-01-31"},
    )

    assert response.status_code == 200
    assert response.json()["price"] == "228.00"
    assert response.json()["delivery_month"] == "2027-01-01"


def test_edit_checks_the_period_against_the_stored_terms(
    trader_client: APIClient, book: Book
) -> None:
    contract = ContractFactory.create(book=book)

    response = trader_client.patch(
        f"/api/v1/contracts/{contract.pk}/", {"delivery_to": "2026-11-30"}
    )

    assert response.status_code == 400
    assert "delivery_to" in response.json()


def test_side_and_counterparty_cannot_be_edited(trader_client: APIClient, book: Book) -> None:
    contract = ContractFactory.create(book=book)

    response = trader_client.patch(
        f"/api/v1/contracts/{contract.pk}/", {"side": "sell", "counterparty": 999}
    )

    assert response.status_code == 200
    contract.refresh_from_db()
    assert contract.side == "buy"


def test_confirmed_contract_cannot_be_edited(trader_client: APIClient, book: Book) -> None:
    contract = ContractFactory.create(book=book, confirmed=True)

    response = trader_client.patch(f"/api/v1/contracts/{contract.pk}/", {"price": "1.00"})

    assert response.status_code == 409
    assert response.json()["code"] == "invalid_state"


def test_put_is_not_allowed(trader_client: APIClient, book: Book) -> None:
    contract = ContractFactory.create(book=book)

    assert trader_client.put(f"/api/v1/contracts/{contract.pk}/", {}).status_code == 405


def test_list_is_paged_by_cursor_newest_first(trader_client: APIClient, book: Book) -> None:
    contracts = ContractFactory.create_batch(5, book=book)

    first = trader_client.get("/api/v1/contracts/", {"page_size": 2}).json()
    second = trader_client.get(first["next"]).json()

    assert [c["id"] for c in first["results"]] == [contracts[4].pk, contracts[3].pk]
    assert [c["id"] for c in second["results"]] == [contracts[2].pk, contracts[1].pk]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ({"status": "confirmed"}, {"confirmed corn"}),
        ({"side": "sell"}, {"sold wheat"}),
        ({"commodity": "CORN"}, {"confirmed corn"}),
        ({"delivery_month": "2027-03-01"}, {"sold wheat"}),
        ({"delivery_month_from": "2027-01-01"}, {"sold wheat"}),
        ({"delivery_month_to": "2026-12-01"}, {"confirmed corn", "draft wheat"}),
    ],
)
def test_list_filters(
    trader_client: APIClient,
    book: Book,
    wheat: Commodity,
    query: dict[str, str],
    expected: set[str],
) -> None:
    corn = CommodityFactory.create(code="CORN")
    named = {
        ContractFactory.create(book=book, commodity=wheat).pk: "draft wheat",
        ContractFactory.create(book=book, commodity=corn, confirmed=True).pk: "confirmed corn",
        ContractFactory.create(
            book=book,
            commodity=wheat,
            side="sell",
            delivery_from="2027-03-02",
            delivery_to="2027-03-30",
        ).pk: "sold wheat",
    }

    results = trader_client.get("/api/v1/contracts/", query).json()["results"]

    assert {named[c["id"]] for c in results} == expected


def test_list_runs_a_fixed_number_of_queries(trader_client: APIClient, book: Book) -> None:
    ContractFactory.create_batch(3, book=book)
    with CaptureQueriesContext(connection) as few:
        trader_client.get("/api/v1/contracts/")
    ContractFactory.create_batch(30, book=book)

    with CaptureQueriesContext(connection) as many:
        response = trader_client.get("/api/v1/contracts/")

    assert len(response.json()["results"]) == 33
    assert len(many) == len(few)


def test_list_query_count(
    trader_client: APIClient, book: Book, django_assert_num_queries: Any
) -> None:
    ContractFactory.create_batch(5, book=book)

    # session, user, user permissions, group permissions, then one page with its joins
    with django_assert_num_queries(5):
        trader_client.get("/api/v1/contracts/")


def test_detail_includes_delivery_progress(trader_client: APIClient, book: Book) -> None:
    contract = ContractFactory.create(
        book=book, confirmed=True, quantity=Decimal(100), delivered_quantity=Decimal(104)
    )

    body = trader_client.get(f"/api/v1/contracts/{contract.pk}/").json()

    assert body["delivered_quantity"] == "104.000"
    assert body["open_quantity"] == "0.000"
    assert body["status"] == Status.CONFIRMED


def test_risk_manager_sees_every_book(risk_client: APIClient, book: Book, other_book: Book) -> None:
    ContractFactory.create(book=book)
    ContractFactory.create(book=other_book)

    assert len(risk_client.get("/api/v1/contracts/").json()["results"]) == 2


def test_trader_sees_only_own_books(
    trader_client: APIClient, trader: User, book: Book, other_book: Book
) -> None:
    mine = ContractFactory.create(book=book)
    ContractFactory.create(book=other_book)

    results = trader_client.get("/api/v1/contracts/").json()["results"]

    assert [c["id"] for c in results] == [mine.pk]
    assert Contract.objects.visible_to(trader).count() == 1
