import os

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
    multiprocess,
)

REQUESTS = Counter(
    "ctrm_http_requests_total", "HTTP requests answered", ["method", "route", "status"]
)
LATENCY = Histogram(
    "ctrm_http_request_duration_seconds",
    "Time to answer an HTTP request",
    ["method", "route"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)
DB_STATEMENTS = Histogram(
    "ctrm_http_request_db_statements",
    "SQL statements run to answer an HTTP request",
    ["route"],
    buckets=(1, 2, 3, 5, 8, 13, 21, 34, 55, 89),
)


def render_metrics() -> tuple[bytes, str]:
    """This process's metrics, or every gunicorn worker's when PROMETHEUS_MULTIPROC_DIR is set.

    Without the shared directory each scrape would see whichever worker answered it.
    """
    if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
        registry = CollectorRegistry()
        multiprocess.MultiProcessCollector(registry)  # type: ignore[no-untyped-call]
        return generate_latest(registry), CONTENT_TYPE_LATEST
    return generate_latest(), CONTENT_TYPE_LATEST
