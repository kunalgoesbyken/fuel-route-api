class DomainError(Exception):
    status_code = 422
    code = "unprocessable"


class UpstreamUnavailable(DomainError):
    status_code = 503
    code = "upstream_unavailable"
