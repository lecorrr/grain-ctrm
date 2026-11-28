from decimal import Decimal

from django.db.models import F, QuerySet, Sum, Value
from django.db.models.functions import NullIf, Round

from grain_ctrm.refdata.models import Counterparty
from grain_ctrm.trading.models import Status
from grain_ctrm.trading.queries import open_notional


def counterparty_exposure() -> QuerySet[Counterparty]:
    """Counterparties with open notional, most used credit line first.

    Open notional is the same figure the credit check on confirmation uses. One join and
    one GROUP BY: a per-counterparty subquery would be repeated for every place the
    annotation is used (select, filter and sort).
    """
    return (
        Counterparty.objects.filter(contracts__status=Status.CONFIRMED)
        .annotate(open_notional=Round(Sum(open_notional("contracts__")), 2))
        .filter(open_notional__gt=0)
        .annotate(
            utilisation_pct=Round(
                F("open_notional") * 100 / NullIf(F("credit_limit"), Value(Decimal(0))), 1
            )
        )
        .order_by(F("utilisation_pct").desc(nulls_first=True), "name")
    )
