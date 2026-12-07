import logging
import time
from functools import cache
from typing import Any
from urllib.parse import urlsplit

import requests
from django.conf import settings
from django.core.cache import caches
from requests.adapters import HTTPAdapter
from urllib3.util import Retry

from core.errors import UpstreamUnavailable

logger = logging.getLogger(__name__)

RETRIES = Retry(
    total=2, backoff_factor=0.5, status_forcelist=(502, 503, 504), allowed_methods={"GET"}
)
SLOT_POLL_SECONDS = 0.1


def get_json(url: str, params: dict[str, Any], service: str) -> Any:
    _wait_for_slot(urlsplit(url).netloc, service)
    try:
        response = _session().get(
            url,
            params=params,
            timeout=(settings.HTTP_CONNECT_TIMEOUT_SECONDS, settings.HTTP_READ_TIMEOUT_SECONDS),
        )
    except requests.RequestException as exc:
        logger.warning(
            "%s request to %s failed: %s", service, urlsplit(url).netloc, type(exc).__name__
        )
        raise UpstreamUnavailable(f"{service} could not be reached") from exc
    if response.status_code >= 500 or response.status_code == 429:
        logger.warning("%s returned HTTP %s", service, response.status_code)
        raise UpstreamUnavailable(f"{service} returned HTTP {response.status_code}")
    try:
        return response.json()
    except ValueError as exc:
        logger.warning("%s returned a non-JSON response", service)
        raise UpstreamUnavailable(f"{service} returned a non-JSON response") from exc


@cache
def _session() -> requests.Session:
    session = requests.Session()
    session.headers["User-Agent"] = settings.HTTP_USER_AGENT
    adapter = HTTPAdapter(max_retries=RETRIES)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def _wait_for_slot(host: str, service: str) -> None:
    interval = settings.UPSTREAM_MIN_INTERVAL_SECONDS
    if interval <= 0:
        return
    deadline = time.monotonic() + settings.UPSTREAM_QUEUE_SECONDS
    while not caches["default"].add(f"upstream-slot:{host}", True, timeout=interval):
        if time.monotonic() >= deadline:
            logger.warning("%s is busy: no request slot within the queue time", service)
            raise UpstreamUnavailable(f"{service} is busy, try again in a few seconds")
        time.sleep(SLOT_POLL_SECONDS)
