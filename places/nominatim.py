import hashlib

from django.conf import settings
from django.core.cache import caches

from core.errors import UpstreamUnavailable
from core.http import get_json

SERVICE = "Nominatim geocoder"


def geocode_us(query: str) -> dict | None:
    url = f"{settings.NOMINATIM_BASE_URL}/search"
    cache_key = "nominatim:" + hashlib.sha256(f"{url}|{query.casefold()}".encode()).hexdigest()
    cached = caches["external"].get(cache_key)
    if cached is not None:
        return cached or None
    results = get_json(
        url, {"q": query, "format": "jsonv2", "countrycodes": "us", "limit": 1}, SERVICE
    )
    if not isinstance(results, list):
        raise UpstreamUnavailable(f"{SERVICE} returned an unexpected response")
    match = results[0] if results else {}
    caches["external"].set(cache_key, match)
    return match or None
