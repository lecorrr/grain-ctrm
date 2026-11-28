from datetime import date

from celery import chain, shared_task
from django.utils import timezone

from grain_ctrm.market.tasks import import_prices_task
from grain_ctrm.risk.snapshots import snapshot_positions


@shared_task(name="risk.snapshot_positions")
def snapshot_positions_task(as_of: str) -> int:
    return snapshot_positions(date.fromisoformat(as_of))


@shared_task(name="risk.close_of_day")
def close_of_day(as_of: str | None = None) -> None:
    """Import the day's prices, then snapshot positions at those prices.

    The snapshot only runs once the import has succeeded, so a day is never valued at the
    previous day's prices by accident.
    """
    day = as_of or timezone.localdate().isoformat()
    chain(import_prices_task.si(day), snapshot_positions_task.si(day)).delay()
