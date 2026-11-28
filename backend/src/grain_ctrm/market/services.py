import logging
from dataclasses import dataclass
from datetime import date

from grain_ctrm.market.models import MarketPrice
from grain_ctrm.market.providers import PriceProvider
from grain_ctrm.refdata.models import Commodity

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ImportResult:
    as_of: date
    saved: int
    unknown_commodities: tuple[str, ...]


def import_prices(as_of: date, provider: PriceProvider) -> ImportResult:
    """Store one day's prices. Running it again for the same day overwrites, never duplicates."""
    commodity_ids = dict(Commodity.objects.values_list("code", "id"))
    points = provider.fetch(as_of, commodity_ids.keys())
    unknown = tuple(sorted({p.commodity_code for p in points} - commodity_ids.keys()))
    rows = [
        MarketPrice(
            commodity_id=commodity_ids[point.commodity_code],
            delivery_month=point.delivery_month,
            as_of=as_of,
            price=point.price,
            source=provider.source,
        )
        for point in points
        if point.commodity_code in commodity_ids
    ]
    MarketPrice.objects.bulk_create(
        rows,
        update_conflicts=True,
        unique_fields=["commodity", "delivery_month", "as_of"],
        update_fields=["price", "source"],
    )
    if unknown:
        logger.warning(
            "prices for unknown commodities skipped",
            extra={"as_of": as_of.isoformat(), "commodities": unknown},
        )
    logger.info("prices imported", extra={"as_of": as_of.isoformat(), "saved": len(rows)})
    return ImportResult(as_of=as_of, saved=len(rows), unknown_commodities=unknown)
