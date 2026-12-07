from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

import numpy as np
from django.conf import settings

from places.services import Location, resolve_location
from routing.geometry import haversine_miles, near_path, padded_bounds, resample
from routing.osrm import Route, fetch_route
from stations.models import FuelStation, pump_price
from stations.selectors import station_points, station_points_in_bounds, stations_by_id
from trips.fuel_plan import FuelOption, Purchase, Vehicle, plan_purchases

CENT = Decimal("0.01")
GALLON_DECIMALS = 2
STARTING_FUEL_REFERENCE_STATIONS = 5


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
class StartingFuelPrice:
    price_per_gallon: Decimal
    reference_stations: int
    farthest_station_miles: float


@dataclass(frozen=True)
class FuelStop:
    route_station: RouteStation
    gallons: float
    cost: Decimal


@dataclass(frozen=True)
class StartingFuel:
    price: StartingFuelPrice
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
    starting_fuel: StartingFuel | None
    stops: list[FuelStop]

    @property
    def total_gallons(self) -> float:
        return sum(purchase.gallons for purchase in self._purchases)

    @property
    def total_cost(self) -> Decimal:
        return sum((purchase.cost for purchase in self._purchases), Decimal("0.00"))

    @property
    def _purchases(self) -> list[StartingFuel | FuelStop]:
        return [*([self.starting_fuel] if self.starting_fuel else []), *self.stops]


def plan_trip(start_query: str, finish_query: str) -> TripPlan:
    rules = PlanningRules.from_settings()
    start = resolve_location(start_query)
    finish = resolve_location(finish_query)
    route = fetch_route(start.coordinates, finish.coordinates)
    path, path_miles = resample(route.points, settings.ROUTE_SAMPLE_MILES)
    distance_miles = float(path_miles[-1])
    options: list[FuelOption] = _fuel_options(path, path_miles, rules.corridor_miles)
    if not any(option.mile == 0 for option in options):
        price = _starting_fuel_price(start)
        options.append(FuelOption(mile=0.0, price=float(price.price_per_gallon), item=price))
    purchases = plan_purchases(
        options,
        distance_miles,
        Vehicle(rules.planning_range_miles, rules.vehicle.miles_per_gallon),
        rules.stop_overhead_dollars,
    )
    starting_fuel = next(
        (_starting_fuel(p) for p in purchases if isinstance(p.option.item, StartingFuelPrice)),
        None,
    )
    stops = [_fuel_stop(p) for p in purchases if isinstance(p.option.item, RouteStation)]
    return TripPlan(start, finish, route, path, distance_miles, rules, starting_fuel, stops)


def _fuel_options(
    path: np.ndarray, path_miles: np.ndarray, corridor_miles: float
) -> list[FuelOption[RouteStation]]:
    points = station_points_in_bounds(*padded_bounds(path, corridor_miles))
    if not points:
        return []
    coordinates = np.array([point[1:3] for point in points], dtype=float)
    indexes, route_miles, offsets = near_path(path, path_miles, coordinates, corridor_miles)
    nearby = [points[index] for index in indexes.tolist()]
    stations = stations_by_id([point[0] for point in nearby])
    return [
        FuelOption(
            mile=_planning_mile(float(mile), corridor_miles),
            price=float(pump_price(price)),
            item=RouteStation(stations[station_id], float(mile), float(offset)),
        )
        for (station_id, _, _, price), mile, offset in zip(
            nearby, route_miles, offsets, strict=True
        )
    ]


def _starting_fuel_price(start: Location) -> StartingFuelPrice:
    points = station_points()
    coordinates = np.array([point[1:3] for point in points], dtype=float)
    distances = haversine_miles(
        coordinates[:, 0],
        coordinates[:, 1],
        np.float64(start.latitude),
        np.float64(start.longitude),
    )
    nearest = np.argsort(distances)[:STARTING_FUEL_REFERENCE_STATIONS]
    prices = [pump_price(points[index][3]) for index in nearest.tolist()]
    return StartingFuelPrice(
        price_per_gallon=pump_price(sum(prices, Decimal(0)) / len(prices)),
        reference_stations=len(prices),
        farthest_station_miles=float(distances[nearest].max()),
    )


def _fuel_stop(purchase: Purchase[RouteStation]) -> FuelStop:
    gallons = round(purchase.gallons, GALLON_DECIMALS)
    station = purchase.option.item.station
    return FuelStop(purchase.option.item, gallons, _cost(gallons, station.pump_price))


def _starting_fuel(purchase: Purchase[StartingFuelPrice]) -> StartingFuel:
    gallons = round(purchase.gallons, GALLON_DECIMALS)
    price = purchase.option.item
    return StartingFuel(price, gallons, _cost(gallons, price.price_per_gallon))


def _planning_mile(route_mile: float, corridor_miles: float) -> float:
    return 0.0 if route_mile <= corridor_miles else route_mile


def _cost(gallons: float, price_per_gallon: Decimal) -> Decimal:
    return (Decimal(str(gallons)) * price_per_gallon).quantize(CENT, rounding=ROUND_HALF_UP)
