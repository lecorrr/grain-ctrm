from decimal import Decimal

from django.db.models import DecimalField, F, OuterRef, QuerySet, Subquery, Sum, Value
from django.db.models.functions import Coalesce, NullIf, Round

from grain_ctrm.refdata.models import Counterparty
from grain_ctrm.trading.models import Contract, Status
from grain_ctrm.trading.queries import open_notional

MONEY = DecimalField(max_digits=19, decimal_places=2)


def counterparty_exposure() -> QuerySet[Counterparty]:
    """Counterparties with open notional, most used credit line first.

    Open notional is the same figure the credit check on confirmation uses.
    """
    per_counterparty = (
        Contract.objects.filter(counterparty=OuterRef("pk"), status=Status.CONFIRMED)
        .values("counterparty")
        .annotate(total=Sum(open_notional()))
        .values("total")
    )
    return (
        Counterparty.objects.annotate(
            open_notional=Round(
                Coalesce(Subquery(per_counterparty, output_field=MONEY), Value(Decimal(0))), 2
            )
        )
        .filter(open_notional__gt=0)
        .annotate(
            utilisation_pct=Round(
                F("open_notional") * 100 / NullIf(F("credit_limit"), Value(Decimal(0))), 1
            )
        )
        .order_by(F("utilisation_pct").desc(nulls_first=True), "name")
    )
