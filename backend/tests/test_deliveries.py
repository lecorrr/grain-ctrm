from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from rest_framework.test import APIClient

from grain_ctrm.accounts.models import User
from grain_ctrm.core.exceptions import NotPermittedError
from grain_ctrm.refdata.models import Book
from grain_ctrm.trading import services
from grain_ctrm.trading.models import Contract
from tests.factories import ContractFactory, DeliveryFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def contract(book: Book) -> Contract:
    return ContractFactory.create(book=book, confirmed=True, quantity=Decimal(1000))


def deliver(
    client: APIClient, contract: Contract, quantity: str, ticket: str = "W-1001"
) -> tuple[int, Any]:
    response = client.post(
        f"/api/v1/contracts/{contract.pk}/deliveries/",
        {"ticket_number": ticket, "delivered_on": "2026-11-20", "quantity": quantity},
    )
    return response.status_code, response.json()


def test_record_a_delivery(trader_client: APIClient, contract: Contract) -> None:
    status, body = deliver(trader_client, contract, "24.500")

    assert status == 201
    assert body["ticket_number"] == "W-1001"
    assert body["created_by"] == "trader"
    contract.refresh_from_db()
    assert contract.delivered_quantity == Decimal("24.500")


def test_deliveries_up_to_the_tolerance_are_accepted(
    trader_client: APIClient, contract: Contract
) -> None:
    assert deliver(trader_client, contract, "1000.000", "W-1")[0] == 201
    assert deliver(trader_client, contract, "50.000", "W-2")[0] == 201

    status, body = deliver(trader_client, contract, "0.001", "W-3")

    assert status == 409
    assert body["code"] == "over_delivery"
    assert "at most 0.000 t more" in body["detail"]


def test_a_ticket_is_recorded_once_per_contract(
    trader_client: APIClient, contract: Contract
) -> None:
    deliver(trader_client, contract, "10.000", "W-7")

    status, body = deliver(trader_client, contract, "10.000", "W-7")

    assert status == 409
    assert body["code"] == "duplicate_ticket"
    contract.refresh_from_db()
    assert contract.delivered_quantity == Decimal("10.000")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("quantity", "0"),
        ("quantity", "-1"),
        ("quantity", "1.0001"),
        ("ticket_number", ""),
        ("ticket_number", "has spaces"),
        ("ticket_number", "X" * 33),
        ("delivered_on", "2999-01-01"),
    ],
)
def test_invalid_deliveries_are_rejected(
    trader_client: APIClient, contract: Contract, field: str, value: str
) -> None:
    payload = {"ticket_number": "W-1", "delivered_on": "2026-11-20", "quantity": "5"}

    response = trader_client.post(
        f"/api/v1/contracts/{contract.pk}/deliveries/", payload | {field: value}
    )

    assert response.status_code == 400
    assert field in response.json()


def test_draft_contracts_take_no_deliveries(trader_client: APIClient, book: Book) -> None:
    draft = ContractFactory.create(book=book)

    status, body = deliver(trader_client, draft, "5.000")

    assert status == 409
    assert body["code"] == "invalid_state"


def test_list_deliveries_newest_first(trader_client: APIClient, contract: Contract) -> None:
    first = DeliveryFactory.create(contract=contract)
    second = DeliveryFactory.create(contract=contract)

    body = trader_client.get(f"/api/v1/contracts/{contract.pk}/deliveries/").json()

    assert [d["id"] for d in body["results"]] == [second.pk, first.pk]


def test_deliveries_of_another_book_are_not_found(
    trader_client: APIClient, other_book: Book
) -> None:
    hidden = ContractFactory.create(book=other_book, confirmed=True)

    assert trader_client.get(f"/api/v1/contracts/{hidden.pk}/deliveries/").status_code == 404
    assert deliver(trader_client, hidden, "1.000")[0] == 404


def test_record_delivery_checks_the_trader_in_the_service(
    other_trader: User, contract: Contract
) -> None:
    with pytest.raises(NotPermittedError):
        services.record_delivery(
            user=other_trader,
            contract_id=contract.pk,
            ticket_number="W-9",
            delivered_on=date(2026, 11, 20),
            quantity=Decimal(1),
        )
