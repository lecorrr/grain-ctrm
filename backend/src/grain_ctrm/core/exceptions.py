from typing import Any

from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler


class DomainError(Exception):
    """A business rule refused the request.

    Subclasses set the HTTP status and a stable ``code`` that clients can branch on.
    """

    status_code = 409
    code = "conflict"


class NotPermittedError(DomainError):
    status_code = 403
    code = "not_permitted"


def exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    if isinstance(exc, DomainError):
        return Response({"detail": str(exc), "code": exc.code}, status=exc.status_code)
    return drf_exception_handler(exc, context)
