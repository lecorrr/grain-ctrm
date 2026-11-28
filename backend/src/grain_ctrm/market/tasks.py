from datetime import date

from celery import shared_task

from grain_ctrm.market.providers import ProviderUnavailableError, build_provider
from grain_ctrm.market.services import import_prices


@shared_task(
    name="market.import_prices",
    autoretry_for=(ProviderUnavailableError,),
    retry_backoff=60,
    retry_backoff_max=900,
    retry_jitter=True,
    max_retries=8,
)
def import_prices_task(as_of: str) -> int:
    return import_prices(date.fromisoformat(as_of), build_provider()).saved
