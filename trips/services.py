from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

import numpy as np
from django.conf import settings

from places.services import Location, resolve_location
from routing.geometry import near_path, padded_bounds, resample
from routing.osrm import Route, fetch_route
from stations.models import FuelStation
from stations.selectors import station_coordinates_in_bounds, stations_by_id
from trips.fuel_plan import FuelOption, Vehicle, plan_purchases

CENT = Decimal("0.01")


@dataclass(frozen=True)
class PlanningRules:
    vehicle: Vehicle
    corridor_miles: float
    stop_overhead_dollars: float

    @property
    def planning_range_miles(self) -> float:
        return self.vehicle.range_miles - 2 * self.corridor_miles

    @classmethod
    def from_settings(cls) -> "PlanningRules":
        return cls(
            vehicle=Vehicle(settings.VEHICLE_RANGE_MILES, settings.VEHICLE_MILES_PER_GALLON),
            corridor_miles=settings.FUEL_CORRIDOR_MILES,
            stop_overhead_dollars=settings.FUEL_STOP_OVERHEAD_DOLLARS,
        )


@dataclass(frozen=True)
class RouteStation:
    station: FuelStation
    route_mile: float
    off_route_miles: float


@dataclass(frozen=True)
class FuelStop:
    route_station: RouteStation
    gallons: float
    cost: Decimal


@dataclass(frozen=True)
class TripPlan:
    start: Location
    finish: Location
    route: Route
    path: np.ndarray
    distance_miles: float
    rules: PlanningRules
    stops: list[FuelStop]

    @property
    def total_gallons(self) -> float:
        return sum(stop.gallons for stop in self.stops)

    @property
    def total_cost(self) -> Decimal:
        return sum((stop.cost for stop in self.stops), Decimal("0.00"))


def plan_trip(start_query: str, finish_query: str) -> TripPlan:
    rules = PlanningRules.from_settings()
    start = resolve_location(start_query)
    finish = resolve_location(finish_query)
    route = fetch_route(start.coordinates, finish.coordinates)
    path, path_miles = resample(route.points, settings.ROUTE_SAMPLE_MILES)
    distance_miles = float(path_miles[-1])
    purchases = plan_purchases(
        _fuel_options(path, path_miles, rules.corridor_miles),
        distance_miles,
        Vehicle(rules.planning_range_miles, rules.vehicle.miles_per_gallon),
        rules.stop_overhead_dollars,
    )
    stops = [
        FuelStop(
            route_station=purchase.option.item,
            gallons=purchase.gallons,
            cost=_cost(purchase.gallons, purchase.option.item.station.pump_price),
        )
        for purchase in purchases
    ]
    return TripPlan(start, finish, route, path, distance_miles, rules, stops)


def _fuel_options(
    path: np.ndarray, path_miles: np.ndarray, corridor_miles: float
) -> list[FuelOption[RouteStation]]:
    rows = station_coordinates_in_bounds(*padded_bounds(path, corridor_miles))
    if not rows:
        return []
    ids = np.array([row[0] for row in rows])
    coordinates = np.array([row[1:] for row in rows])
    indexes, route_miles, offsets = near_path(path, path_miles, coordinates, corridor_miles)
    stations = stations_by_id(ids[indexes].tolist())
    return [
        FuelOption(
            mile=_planning_mile(float(mile), corridor_miles),
            price=float(stations[station_id].pump_price),
            item=RouteStation(stations[station_id], float(mile), float(offset)),
        )
        for station_id, mile, offset in zip(
            ids[indexes].tolist(), route_miles, offsets, strict=True
        )
    ]


def _planning_mile(route_mile: float, corridor_miles: float) -> float:
    return 0.0 if route_mile <= corridor_miles else route_mile


def _cost(gallons: float, price_per_gallon: Decimal) -> Decimal:
    return (Decimal(str(gallons)) * price_per_gallon).quantize(CENT, rounding=ROUND_HALF_UP)
