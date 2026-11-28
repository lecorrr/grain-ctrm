import logging

from django.conf import settings
from django.db import DatabaseError, connection
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.http import require_GET
from redis import Redis, RedisError

from grain_ctrm import __version__
from grain_ctrm.core.metrics import render_metrics

logger = logging.getLogger(__name__)


@require_GET
def healthz(request: HttpRequest) -> JsonResponse:
    """Liveness. Checks nothing else, so a database outage does not restart the process."""
    return JsonResponse({"status": "ok", "version": __version__})


@require_GET
def readyz(request: HttpRequest) -> JsonResponse:
    """Readiness: PostgreSQL and Redis both answer."""
    checks = {"database": _check_database(), "redis": _check_redis()}
    ready = all(result == "ok" for result in checks.values())
    return JsonResponse(
        {"status": "ok" if ready else "unavailable", "checks": checks, "version": __version__},
        status=200 if ready else 503,
    )


def _check_database() -> str:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except DatabaseError:
        logger.warning("readiness check: database unavailable", exc_info=True)
        return "unavailable"
    return "ok"


def _check_redis() -> str:
    client = Redis.from_url(settings.REDIS_URL, socket_connect_timeout=1, socket_timeout=1)
    try:
        client.ping()
    except RedisError:
        logger.warning("readiness check: redis unavailable", exc_info=True)
        return "unavailable"
    finally:
        client.close()
    return "ok"


@require_GET
def metrics(request: HttpRequest) -> HttpResponse:
    payload, content_type = render_metrics()
    return HttpResponse(payload, content_type=content_type)
