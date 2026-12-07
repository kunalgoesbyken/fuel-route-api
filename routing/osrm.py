import hashlib
from dataclasses import dataclass
from enum import StrEnum

import numpy as np
from django.conf import settings
from django.core.cache import cache

from core.errors import DomainError
from core.http import get_json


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
    cache_key = "osrm:" + hashlib.sha256(waypoints.encode()).hexdigest()
    cached = cache.get(cache_key)
    if cached is not None:
        return _route(cached, RouteSource.CACHE)
    payload = get_json(
        f"{settings.OSRM_BASE_URL}/route/v1/driving/{waypoints}",
        {"overview": "full", "geometries": "geojson", "steps": "false"},
        "OSRM routing service",
    )
    if payload.get("code") != "Ok" or not payload.get("routes"):
        raise RouteNotFound(payload.get("message") or "No drivable route between these locations")
    route = payload["routes"][0]
    cache.set(cache_key, route, settings.EXTERNAL_CACHE_SECONDS)
    return _route(route, RouteSource.OSRM)


def _route(route: dict, source: RouteSource) -> Route:
    lon_lat = np.asarray(route["geometry"]["coordinates"], dtype=float)
    return Route(
        points=lon_lat[:, ::-1],
        duration_seconds=route["duration"],
        source=source,
    )
