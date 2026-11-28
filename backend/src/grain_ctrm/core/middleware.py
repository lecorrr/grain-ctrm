import logging
import re
import time
import uuid
from collections.abc import Callable
from typing import Any

from django.db import connection
from django.http import HttpRequest, HttpResponse

from grain_ctrm.core.metrics import DB_STATEMENTS, LATENCY, REQUESTS

logger = logging.getLogger("grain_ctrm.request")

REQUEST_ID_HEADER = "X-Request-ID"
_REQUEST_ID = re.compile(r"[A-Za-z0-9-]{8,64}")
# Probes and scrapes would drown everything else.
_QUIET_PATHS = frozenset({"/healthz", "/readyz", "/metrics"})


class _StatementCounter:
    def __init__(self) -> None:
        self.count = 0

    def __call__(
        self,
        execute: Callable[..., Any],
        sql: str,
        params: Any,
        many: bool,
        context: dict[str, Any],
    ) -> Any:
        self.count += 1
        return execute(sql, params, many, context)


class RequestLogMiddleware:
    """Log and measure every request: id, route, status, duration and SQL statement count.

    The statement count is the quickest way to spot an N+1 query in production.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        incoming = request.headers.get(REQUEST_ID_HEADER, "")
        request_id = incoming if _REQUEST_ID.fullmatch(incoming) else uuid.uuid4().hex
        counter = _StatementCounter()
        started = time.perf_counter()
        with connection.execute_wrapper(counter):
            response = self.get_response(request)
        duration = time.perf_counter() - started
        response[REQUEST_ID_HEADER] = request_id
        if request.path not in _QUIET_PATHS:
            self._record(request, response, request_id, duration, counter.count)
        return response

    def _record(
        self,
        request: HttpRequest,
        response: HttpResponse,
        request_id: str,
        duration: float,
        statements: int,
    ) -> None:
        # The URL pattern, not the path, keeps the label set small.
        match = request.resolver_match
        route = match.route if match else "unmatched"
        method = request.method or ""
        REQUESTS.labels(method, route, str(response.status_code)).inc()
        LATENCY.labels(method, route).observe(duration)
        DB_STATEMENTS.labels(route).observe(statements)
        user = getattr(request, "user", None)
        logger.info(
            "%s %s %s",
            method,
            request.path,
            response.status_code,
            extra={
                "request_id": request_id,
                "route": route,
                "status": response.status_code,
                "duration_ms": round(duration * 1000, 1),
                "db_queries": statements,
                "user_id": user.pk if user is not None and user.is_authenticated else None,
            },
        )
