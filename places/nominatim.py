import hashlib

from django.conf import settings
from django.core.cache import cache

from core.errors import UpstreamUnavailable
from core.http import get_json


def geocode_us(query: str) -> dict | None:
    cache_key = "nominatim:" + hashlib.sha256(query.casefold().encode()).hexdigest()
    cached = cache.get(cache_key)
    if cached is not None:
        return cached or None
    results = get_json(
        f"{settings.NOMINATIM_BASE_URL}/search",
        {"q": query, "format": "jsonv2", "countrycodes": "us", "limit": 1},
        "Nominatim geocoder",
    )
    if not isinstance(results, list):
        raise UpstreamUnavailable("Nominatim geocoder returned an unexpected response")
    match = results[0] if results else {}
    cache.set(cache_key, match, settings.EXTERNAL_CACHE_SECONDS)
    return match or None
