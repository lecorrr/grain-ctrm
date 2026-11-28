import sentry_sdk
from sentry_sdk.integrations.celery import CeleryIntegration
from sentry_sdk.integrations.django import DjangoIntegration


def init_sentry(*, dsn: str, environment: str, release: str, traces_sample_rate: float) -> None:
    """Send errors to Sentry when a DSN is configured; without one, do nothing."""
    if not dsn:
        return
    sentry_sdk.init(
        dsn=dsn,
        environment=environment,
        release=release,
        traces_sample_rate=traces_sample_rate,
        # No user identity and no request bodies: errors carry ids, not trading data.
        data_collection={"user_info": False, "http_bodies": []},
        integrations=[DjangoIntegration(), CeleryIntegration()],
    )
