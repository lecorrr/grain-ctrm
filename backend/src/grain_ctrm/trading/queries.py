from decimal import Decimal

from django.db.models import F, Sum, Value
from django.db.models.expressions import CombinedExpression
from django.db.models.functions import Greatest

from grain_ctrm.trading.models import Contract, Status


def open_quantity() -> Greatest:
    """Tonnes still to deliver. Delivering more than the contract quantity, within the
    tolerance, leaves nothing open rather than a negative amount."""
    return Greatest(F("quantity") - F("delivered_quantity"), Value(Decimal(0)))


def open_notional() -> CombinedExpression:
    """USD value of the tonnes still to deliver, at the contract price."""
    return open_quantity() * F("price")


def open_notional_of(counterparty_id: int) -> Decimal:
    total = Contract.objects.filter(
        counterparty_id=counterparty_id, status=Status.CONFIRMED
    ).aggregate(total=Sum(open_notional()))["total"]
    return total if total is not None else Decimal(0)
