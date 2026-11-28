from decimal import Decimal

from django.db.models import F, Sum, Value
from django.db.models.expressions import CombinedExpression
from django.db.models.functions import Greatest

from grain_ctrm.trading.models import Contract, Status


def open_quantity(via: str = "") -> Greatest:
    """Tonnes still to deliver. Delivering more than the contract quantity, within the
    tolerance, leaves nothing open rather than a negative amount.

    `via` is the relation path from another model, such as "contracts__".
    """
    return Greatest(F(f"{via}quantity") - F(f"{via}delivered_quantity"), Value(Decimal(0)))


def open_notional(via: str = "") -> CombinedExpression:
    """USD value of the tonnes still to deliver, at the contract price."""
    return open_quantity(via) * F(f"{via}price")


def open_notional_of(counterparty_id: int) -> Decimal:
    total = Contract.objects.filter(
        counterparty_id=counterparty_id, status=Status.CONFIRMED
    ).aggregate(total=Sum(open_notional()))["total"]
    return total if total is not None else Decimal(0)
