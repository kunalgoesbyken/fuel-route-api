from typing import Any

import requests
from django.conf import settings

from core.errors import UpstreamUnavailable

_session = requests.Session()


def get_json(url: str, params: dict[str, Any], service: str) -> Any:
    try:
        response = _session.get(
            url,
            params=params,
            headers={"User-Agent": settings.HTTP_USER_AGENT},
            timeout=settings.HTTP_TIMEOUT_SECONDS,
        )
    except requests.RequestException as exc:
        raise UpstreamUnavailable(f"{service} could not be reached: {exc}") from exc
    if response.status_code >= 500 or response.status_code == 429:
        raise UpstreamUnavailable(f"{service} returned HTTP {response.status_code}")
    try:
        return response.json()
    except ValueError as exc:
        raise UpstreamUnavailable(f"{service} returned a non-JSON response") from exc
