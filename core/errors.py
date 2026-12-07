from rest_framework.response import Response
from rest_framework.views import exception_handler


class DomainError(Exception):
    status_code = 422
    code = "unprocessable"


class UpstreamUnavailable(DomainError):
    status_code = 503
    code = "upstream_unavailable"


def api_exception_handler(exc: Exception, context: dict) -> Response | None:
    if isinstance(exc, DomainError):
        return Response({"error": exc.code, "detail": str(exc)}, status=exc.status_code)
    return exception_handler(exc, context)
