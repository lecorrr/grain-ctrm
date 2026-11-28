"""Every change to a contract or its deliveries goes through this module.

Views, tasks and commands call these functions and never save a Contract or a Delivery
themselves. Each function locks the rows it decides on, so its checks still hold when
requests race. Lock order everywhere: counterparty first, then contract.
"""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from django.db import transaction

from grain_ctrm.accounts.models import User
from grain_ctrm.core.exceptions import DomainError, NotPermittedError
from grain_ctrm.refdata.models import Book, Commodity, Counterparty
from grain_ctrm.trading.models import Contract, Delivery, Status
from grain_ctrm.trading.queries import open_notional_of

EDITABLE_TERMS = frozenset(
    {"quantity", "tolerance_pct", "price", "incoterm", "delivery_from", "delivery_to"}
)


class ContractStateError(DomainError):
    code = "invalid_state"


class InactiveCounterpartyError(DomainError):
    code = "inactive_counterparty"


class CreditLimitExceededError(DomainError):
    code = "credit_limit_exceeded"


class OverDeliveryError(DomainError):
    code = "over_delivery"


class UnderDeliveredError(DomainError):
    code = "under_delivered"


class DuplicateTicketError(DomainError):
    code = "duplicate_ticket"


@dataclass(frozen=True)
class ContractTerms:
    side: str
    book: Book
    counterparty: Counterparty
    commodity: Commodity
    quantity: Decimal
    price: Decimal
    incoterm: str
    delivery_from: date
    delivery_to: date
    tolerance_pct: Decimal = Decimal("5.00")


def create_contract(*, user: User, terms: ContractTerms) -> Contract:
    _ensure_can_trade(user, terms.book, "trading.add_contract")
    if not terms.counterparty.is_active:
        raise InactiveCounterpartyError(f"{terms.counterparty.name} is not active.")
    return Contract.objects.create(
        side=terms.side,
        book=terms.book,
        counterparty=terms.counterparty,
        commodity=terms.commodity,
        quantity=terms.quantity,
        tolerance_pct=terms.tolerance_pct,
        price=terms.price,
        incoterm=terms.incoterm,
        delivery_from=terms.delivery_from,
        delivery_to=terms.delivery_to,
        created_by=user,
    )


def update_draft(*, user: User, contract_id: int, changes: dict[str, Any]) -> Contract:
    unknown = changes.keys() - EDITABLE_TERMS
    if unknown:
        raise ValueError(f"not editable: {sorted(unknown)}")
    with transaction.atomic():
        contract = _lock_contract(contract_id)
        _ensure_can_trade(user, contract.book)
        if contract.status != Status.DRAFT:
            raise ContractStateError(
                f"{contract.reference} is {contract.status}; only drafts can be edited."
            )
        for field, value in changes.items():
            setattr(contract, field, value)
        contract.save(update_fields=list(changes))
    return contract


def confirm_contract(*, user: User, contract_id: int, now: datetime) -> Contract:
    with transaction.atomic():
        # The counterparty row is the lock that serialises credit checks: two contracts
        # with one counterparty cannot both pass against the same headroom.
        counterparty_id = Contract.objects.values_list("counterparty_id", flat=True).get(
            pk=contract_id
        )
        counterparty = Counterparty.objects.select_for_update().get(pk=counterparty_id)
        contract = _lock_contract(contract_id)
        _ensure_can_trade(user, contract.book)
        if contract.status != Status.DRAFT:
            raise ContractStateError(
                f"{contract.reference} is {contract.status}; only drafts can be confirmed."
            )
        if not counterparty.is_active:
            raise InactiveCounterpartyError(f"{counterparty.name} is not active.")
        _check_credit(counterparty, contract)
        contract.status = Status.CONFIRMED
        contract.confirmed_at = now
        contract.save(update_fields=["status", "confirmed_at"])
    return contract


def cancel_contract(*, user: User, contract_id: int, now: datetime) -> Contract:
    with transaction.atomic():
        contract = _lock_contract(contract_id)
        _ensure_can_trade(user, contract.book)
        if contract.status not in (Status.DRAFT, Status.CONFIRMED):
            raise ContractStateError(f"{contract.reference} is already {contract.status}.")
        if contract.delivered_quantity > 0:
            raise ContractStateError(
                f"{contract.reference} has deliveries; complete it instead of cancelling."
            )
        contract.status = Status.CANCELLED
        contract.closed_at = now
        contract.save(update_fields=["status", "closed_at"])
    return contract


def complete_contract(*, user: User, contract_id: int, now: datetime) -> Contract:
    with transaction.atomic():
        contract = _lock_contract(contract_id)
        _ensure_can_trade(user, contract.book)
        if contract.status != Status.CONFIRMED:
            raise ContractStateError(
                f"{contract.reference} is {contract.status}; only confirmed contracts complete."
            )
        if contract.delivered_quantity < contract.min_quantity:
            raise UnderDeliveredError(
                f"{contract.reference} needs at least {contract.min_quantity:.3f} t delivered "
                f"to complete; {contract.delivered_quantity:.3f} t so far."
            )
        contract.status = Status.COMPLETED
        contract.closed_at = now
        contract.save(update_fields=["status", "closed_at"])
    return contract


def record_delivery(
    *,
    user: User,
    contract_id: int,
    ticket_number: str,
    delivered_on: date,
    quantity: Decimal,
) -> Delivery:
    with transaction.atomic():
        contract = _lock_contract(contract_id)
        _ensure_can_trade(user, contract.book, "trading.add_delivery")
        if contract.status != Status.CONFIRMED:
            raise ContractStateError(
                f"{contract.reference} is {contract.status}; deliveries need a confirmed contract."
            )
        # The contract row lock keeps both checks valid until commit.
        if contract.deliveries.filter(ticket_number=ticket_number).exists():
            raise DuplicateTicketError(
                f"Ticket {ticket_number} is already recorded on {contract.reference}."
            )
        delivered = contract.delivered_quantity + quantity
        if delivered > contract.max_quantity:
            remaining = contract.max_quantity - contract.delivered_quantity
            raise OverDeliveryError(
                f"{contract.reference} accepts at most {remaining:.3f} t more "
                f"({contract.tolerance_pct}% tolerance)."
            )
        delivery = Delivery.objects.create(
            contract=contract,
            ticket_number=ticket_number,
            delivered_on=delivered_on,
            quantity=quantity,
            created_by=user,
        )
        contract.delivered_quantity = delivered
        contract.save(update_fields=["delivered_quantity"])
    return delivery


def _lock_contract(contract_id: int) -> Contract:
    return (
        Contract.objects.select_for_update(of=("self",)).select_related("book").get(pk=contract_id)
    )


def _ensure_can_trade(user: User, book: Book, permission: str = "trading.change_contract") -> None:
    if not (user.has_perm(permission) and book.has_trader(user)):
        raise NotPermittedError(f"{user.username} may not trade in book {book.name}.")


def _check_credit(counterparty: Counterparty, contract: Contract) -> None:
    exposure = open_notional_of(counterparty.pk)
    added = contract.quantity * contract.price
    if exposure + added > counterparty.credit_limit:
        raise CreditLimitExceededError(
            f"Confirming {contract.reference} adds {added:,.2f} USD to {counterparty.name}'s "
            f"open notional of {exposure:,.2f} USD; the credit limit is "
            f"{counterparty.credit_limit:,.2f} USD."
        )
