from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from grain_ctrm.refdata.models import Book, Counterparty
from grain_ctrm.trading.models import Contract
from tests.factories import ContractFactory

pytestmark = pytest.mark.django_db

API_ROUTES = [
    ("get", "/api/v1/auth/me/"),
    ("post", "/api/v1/auth/logout/"),
    ("get", "/api/v1/commodities/"),
    ("get", "/api/v1/books/"),
    ("get", "/api/v1/counterparties/"),
    ("get", "/api/v1/contracts/"),
    ("post", "/api/v1/contracts/"),
    ("get", "/api/v1/prices/curve/?commodity=WHEAT"),
    ("get", "/api/v1/positions/"),
    ("get", "/api/v1/positions/history/"),
    ("get", "/api/v1/exposure/"),
]

OBJECT_ROUTES = [
    ("get", "/api/v1/contracts/{id}/"),
    ("patch", "/api/v1/contracts/{id}/"),
    ("post", "/api/v1/contracts/{id}/confirm/"),
    ("post", "/api/v1/contracts/{id}/cancel/"),
    ("post", "/api/v1/contracts/{id}/complete/"),
    ("get", "/api/v1/contracts/{id}/deliveries/"),
    ("post", "/api/v1/contracts/{id}/deliveries/"),
]


@pytest.fixture
def hidden_contract(other_book: Book) -> Contract:
    return ContractFactory.create(book=other_book, confirmed=True)


@pytest.mark.parametrize(("method", "url"), API_ROUTES + OBJECT_ROUTES)
def test_every_route_needs_a_login(method: str, url: str) -> None:
    response = getattr(APIClient(), method)(url.format(id=1))

    assert response.status_code == 401


@pytest.mark.parametrize(("method", "url"), OBJECT_ROUTES)
def test_contracts_of_other_books_are_not_found(
    trader_client: APIClient, hidden_contract: Contract, method: str, url: str
) -> None:
    response = getattr(trader_client, method)(url.format(id=hidden_contract.pk), {})

    assert response.status_code == 404


def test_book_list_shows_own_books_with_trading_rights(
    trader_client: APIClient, book: Book, other_book: Book
) -> None:
    assert trader_client.get("/api/v1/books/").json() == [
        {"id": book.pk, "name": "Export wheat", "can_trade": True}
    ]


def test_risk_manager_sees_all_books_without_trading_rights(
    risk_client: APIClient, book: Book, other_book: Book
) -> None:
    books = risk_client.get("/api/v1/books/").json()

    assert {b["name"]: b["can_trade"] for b in books} == {
        "Export wheat": False,
        "Oilseeds": False,
    }


def test_traders_cannot_change_credit_limits(
    trader_client: APIClient, counterparty: Counterparty
) -> None:
    response = trader_client.patch(
        f"/api/v1/counterparties/{counterparty.pk}/", {"credit_limit": "1.00"}
    )

    assert response.status_code == 403


def test_risk_manager_changes_a_credit_limit(
    risk_client: APIClient, counterparty: Counterparty
) -> None:
    response = risk_client.patch(
        f"/api/v1/counterparties/{counterparty.pk}/",
        {"credit_limit": "750000.00", "name": "Renamed"},
    )

    assert response.status_code == 200
    counterparty.refresh_from_db()
    assert counterparty.credit_limit == Decimal("750000.00")
    assert counterparty.name == "Steppe Harvest Farm"


def test_credit_limit_cannot_be_negative(
    risk_client: APIClient, counterparty: Counterparty
) -> None:
    response = risk_client.patch(
        f"/api/v1/counterparties/{counterparty.pk}/", {"credit_limit": "-1.00"}
    )

    assert response.status_code == 400


def test_traders_cannot_see_exposure(trader_client: APIClient) -> None:
    assert trader_client.get("/api/v1/exposure/").status_code == 403


def test_counterparties_are_searchable_by_name(
    trader_client: APIClient, counterparty: Counterparty
) -> None:
    results = trader_client.get("/api/v1/counterparties/", {"name": "steppe"}).json()["results"]

    assert [c["name"] for c in results] == ["Steppe Harvest Farm"]
