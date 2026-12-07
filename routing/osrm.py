import hashlib
from dataclasses import dataclass
from enum import StrEnum

import numpy as np
from django.conf import settings
from django.core.cache import caches

from core.errors import DomainError, UpstreamUnavailable
from core.http import get_json

SERVICE = "OSRM routing service"


class RouteNotFound(DomainError):
    code = "route_not_found"


class RouteSource(StrEnum):
    OSRM = "osrm"
    CACHE = "cache"


@dataclass(frozen=True)
class Route:
    points: np.ndarray
    duration_seconds: float
    source: RouteSource


Coordinates = tuple[float, float]


def fetch_route(origin: Coordinates, destination: Coordinates) -> Route:
    waypoints = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in (origin, destination))
    url = f"{settings.OSRM_BASE_URL}/route/v1/driving/{waypoints}"
    cache_key = "osrm:" + hashlib.sha256(url.encode()).hexdigest()
    cached = caches["external"].get(cache_key)
    if cached is not None:
        return Route(cached["points"], cached["duration_seconds"], RouteSource.CACHE)
    payload = get_json(
        url, {"overview": "full", "geometries": "geojson", "steps": "false"}, SERVICE
    )
    if not isinstance(payload, dict):
        raise UpstreamUnavailable(f"{SERVICE} returned an unexpected response")
    if payload.get("code") != "Ok" or not payload.get("routes"):
        raise RouteNotFound(payload.get("message") or "No drivable route between these locations")
    route = payload["routes"][0]
    points = np.asarray(route["geometry"]["coordinates"], dtype=float)[:, ::-1].copy()
    caches["external"].set(
        cache_key, {"points": points, "duration_seconds": float(route["duration"])}
    )
    return Route(points, float(route["duration"]), RouteSource.OSRM)
