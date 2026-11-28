from datetime import date

from django.db.models import QuerySet

from grain_ctrm.market.models import MarketPrice
from grain_ctrm.refdata.models import Commodity


def forward_curve(commodity: Commodity, as_of: date) -> QuerySet[MarketPrice]:
    """For each delivery month from as_of's month on, the latest price published by as_of."""
    return (
        MarketPrice.objects.filter(
            commodity=commodity, as_of__lte=as_of, delivery_month__gte=as_of.replace(day=1)
        )
        .order_by("delivery_month", "-as_of")
        .distinct("delivery_month")
    )
