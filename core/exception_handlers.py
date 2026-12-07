import logging

from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler

from core.errors import DomainError

logger = logging.getLogger(__name__)


def api_exception_handler(exc: Exception, context: dict) -> Response | None:
    if isinstance(exc, DomainError):
        if exc.status_code >= 500:
            logger.warning("%s: %s", exc.code, exc)
        return Response({"error": exc.code, "detail": str(exc)}, status=exc.status_code)
    response = exception_handler(exc, context)
    if response is None or not isinstance(exc, APIException):
        return response
    response.data = _error_body(exc, response.data)
    return response


def _error_body(exc: APIException, data: object) -> dict:
    if isinstance(exc, ValidationError) and isinstance(data, dict):
        return {
            "error": "invalid_input",
            "detail": f"Missing or invalid query parameters: {', '.join(data)}",
            "fields": data,
        }
    return {"error": exc.default_code, "detail": str(exc.detail)}
