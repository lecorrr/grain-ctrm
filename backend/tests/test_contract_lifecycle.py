from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from grain_ctrm.accounts.models import User
from grain_ctrm.core.exceptions import NotPermittedError
from grain_ctrm.refdata.models import Book, Counterparty
from grain_ctrm.trading import services
from grain_ctrm.trading.models import Status
from tests.factories import NOW, ContractFactory, CounterpartyFactory

pytestmark = pytest.mark.django_db


def test_confirm_a_draft(trader_client: APIClient, book: Book) -> None:
    contract = ContractFactory.create(book=book)

    response = trader_client.post(f"/api/v1/contracts/{contract.pk}/confirm/")

    assert response.status_code == 200
    assert response.json()["status"] == "confirmed"
    assert response.json()["confirmed_at"] is not None


@pytest.mark.parametrize(
    ("action", "from_status", "code"),
    [
        ("confirm", Status.CONFIRMED, "invalid_state"),
        ("confirm", Status.CANCELLED, "invalid_state"),
        ("cancel", Status.COMPLETED, "invalid_state"),
        ("cancel", Status.CANCELLED, "invalid_state"),
        ("complete", Status.DRAFT, "invalid_state"),
        ("complete", Status.CANCELLED, "invalid_state"),
    ],
)
def test_transitions_that_are_not_allowed(
    trader_client: APIClient, book: Book, action: str, from_status: Status, code: str
) -> None:
    contract = ContractFactory.create(
        book=book,
        status=from_status,
        confirmed_at=None if from_status in (Status.DRAFT, Status.CANCELLED) else NOW,
        closed_at=NOW if from_status in (Status.COMPLETED, Status.CANCELLED) else None,
    )

    response = trader_client.post(f"/api/v1/contracts/{contract.pk}/{action}/")

    assert response.status_code == 409
    assert response.json()["code"] == code
    contract.refresh_from_db()
    assert contract.status == from_status


def test_confirm_within_the_credit_limit(trader: User, book: Book) -> None:
    counterparty = CounterpartyFactory.create(credit_limit=Decimal("500000.00"))
    ContractFactory.create(
        book=book,
        counterparty=counterparty,
        confirmed=True,
        quantity=Decimal(1000),
        delivered_quantity=Decimal(400),
        price=Decimal("250.00"),
    )
    # Open notional: 600 t x 250 = 150,000; this one adds 1,400 t x 250 = 350,000.
    draft = ContractFactory.create(
        book=book, counterparty=counterparty, quantity=Decimal(1400), price=Decimal("250.00")
    )

    services.confirm_contract(user=trader, contract_id=draft.pk, now=NOW)

    draft.refresh_from_db()
    assert draft.status == Status.CONFIRMED


def test_confirm_over_the_credit_limit_is_refused(trader_client: APIClient, book: Book) -> None:
    counterparty = CounterpartyFactory.create(
        name="Riverbend Grain", credit_limit=Decimal("500000.00")
    )
    ContractFactory.create(
        book=book,
        counterparty=counterparty,
        confirmed=True,
        quantity=Decimal(600),
        price=Decimal("250.00"),
    )
    draft = ContractFactory.create(
        book=book,
        counterparty=counterparty,
        quantity=Decimal("1400.004"),
        price=Decimal("250.00"),
    )

    response = trader_client.post(f"/api/v1/contracts/{draft.pk}/confirm/")

    assert response.status_code == 409
    assert response.json()["code"] == "credit_limit_exceeded"
    assert "350,001.00 USD" in response.json()["detail"]
    assert "Riverbend Grain" in response.json()["detail"]


def test_drafts_and_closed_contracts_do_not_use_credit(trader: User, book: Book) -> None:
    counterparty = CounterpartyFactory.create(credit_limit=Decimal("100000.00"))
    ContractFactory.create(book=book, counterparty=counterparty, quantity=Decimal(5000))
    ContractFactory.create(
        book=book,
        counterparty=counterparty,
        status=Status.COMPLETED,
        confirmed_at=NOW,
        closed_at=NOW,
        quantity=Decimal(5000),
        delivered_quantity=Decimal(5000),
    )
    draft = ContractFactory.create(
        book=book, counterparty=counterparty, quantity=Decimal(400), price=Decimal("250.00")
    )

    services.confirm_contract(user=trader, contract_id=draft.pk, now=NOW)


def test_confirm_with_an_inactive_counterparty_is_refused(trader: User, book: Book) -> None:
    counterparty = CounterpartyFactory.create(is_active=False)
    draft = ContractFactory.create(book=book, counterparty=counterparty)

    with pytest.raises(services.InactiveCounterpartyError, match="is not active"):
        services.confirm_contract(user=trader, contract_id=draft.pk, now=NOW)


def test_cancel_a_confirmed_contract_without_deliveries(
    trader_client: APIClient, book: Book
) -> None:
    contract = ContractFactory.create(book=book, confirmed=True)

    response = trader_client.post(f"/api/v1/contracts/{contract.pk}/cancel/")

    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"
    assert response.json()["closed_at"] is not None


def test_cancel_after_deliveries_is_refused(trader_client: APIClient, book: Book) -> None:
    contract = ContractFactory.create(book=book, confirmed=True, delivered_quantity=Decimal(10))

    response = trader_client.post(f"/api/v1/contracts/{contract.pk}/cancel/")

    assert response.status_code == 409
    assert "complete it instead" in response.json()["detail"]


@pytest.mark.parametrize(
    ("delivered", "completes"),
    [("949.999", False), ("950.000", True), ("1000.000", True), ("1050.000", True)],
)
def test_complete_needs_the_quantity_within_tolerance(
    trader: User, book: Book, delivered: str, completes: bool
) -> None:
    contract = ContractFactory.create(
        book=book, confirmed=True, quantity=Decimal(1000), delivered_quantity=Decimal(delivered)
    )

    if completes:
        services.complete_contract(user=trader, contract_id=contract.pk, now=NOW)
        contract.refresh_from_db()
        assert contract.status == Status.COMPLETED
    else:
        with pytest.raises(services.UnderDeliveredError, match=r"at least 950\.000 t"):
            services.complete_contract(user=trader, contract_id=contract.pk, now=NOW)


@pytest.mark.parametrize("action", ["confirm", "cancel"])
def test_trader_outside_the_book_cannot_act_on_it(
    other_trader: User, book: Book, counterparty: Counterparty, action: str
) -> None:
    contract = ContractFactory.create(book=book, counterparty=counterparty)
    act = {"confirm": services.confirm_contract, "cancel": services.cancel_contract}[action]

    with pytest.raises(NotPermittedError, match="may not trade in book Export wheat"):
        act(user=other_trader, contract_id=contract.pk, now=NOW)


def test_risk_manager_cannot_confirm(risk_client: APIClient, book: Book) -> None:
    contract = ContractFactory.create(book=book)

    assert risk_client.post(f"/api/v1/contracts/{contract.pk}/confirm/").status_code == 403


def test_update_draft_refuses_fields_that_are_not_terms(trader: User, book: Book) -> None:
    contract = ContractFactory.create(book=book)

    with pytest.raises(ValueError, match=r"not editable: \['status'\]"):
        services.update_draft(user=trader, contract_id=contract.pk, changes={"status": "x"})
