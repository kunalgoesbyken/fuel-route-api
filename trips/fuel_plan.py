from collections.abc import Sequence
from dataclasses import dataclass

from core.errors import DomainError

EPSILON = 1e-9


class FuelUnreachable(DomainError):
    code = "fuel_unreachable"


@dataclass(frozen=True)
class FuelOption[T]:
    mile: float
    price: float
    item: T


@dataclass(frozen=True)
class Purchase[T]:
    option: FuelOption[T]
    gallons: float


@dataclass(frozen=True)
class Vehicle:
    range_miles: float
    miles_per_gallon: float

    @property
    def tank_gallons(self) -> float:
        return self.range_miles / self.miles_per_gallon


@dataclass(frozen=True)
class _Arrival:
    cost: float
    fuel: float
    stop_index: int | None = None
    bought: float = 0.0
    previous: "_Arrival | None" = None


def plan_purchases[T](
    options: Sequence[FuelOption[T]],
    trip_miles: float,
    vehicle: Vehicle,
    stop_overhead: float,
) -> list[Purchase[T]]:
    if trip_miles <= EPSILON:
        return []
    stops = _cheapest_per_mile(options)
    if not stops or stops[0].mile > EPSILON:
        raise FuelUnreachable("No fuel is available at the start of the route")
    finish = _cheapest_finish(stops, trip_miles, vehicle, stop_overhead)
    purchases = []
    arrival: _Arrival | None = finish
    while arrival is not None and arrival.stop_index is not None:
        if arrival.bought > EPSILON:
            purchases.append(Purchase(stops[arrival.stop_index], arrival.bought))
        arrival = arrival.previous
    return purchases[::-1]


def _cheapest_per_mile[T](options: Sequence[FuelOption[T]]) -> list[FuelOption[T]]:
    cheapest: dict[float, FuelOption[T]] = {}
    for option in options:
        current = cheapest.get(option.mile)
        if current is None or option.price < current.price:
            cheapest[option.mile] = option
    return sorted(cheapest.values(), key=lambda option: option.mile)


def _cheapest_finish[T](
    stops: list[FuelOption[T]], trip_miles: float, vehicle: Vehicle, stop_overhead: float
) -> _Arrival:
    arrivals: list[list[_Arrival]] = [[] for _ in stops]
    arrivals[0].append(_Arrival(cost=0.0, fuel=0.0))
    finishes: list[_Arrival] = []
    for index, stop in enumerate(stops):
        options = _pareto_by_fuel(arrivals[index])
        if not options:
            continue
        to_finish = (trip_miles - stop.mile) / vehicle.miles_per_gallon
        if to_finish <= vehicle.tank_gallons + EPSILON:
            finishes.extend(
                _leave_with(stop, index, options, stop_overhead, to_finish, fuel_after=0.0)
            )
        for ahead in range(index + 1, len(stops)):
            gap = (stops[ahead].mile - stop.mile) / vehicle.miles_per_gallon
            if gap > vehicle.tank_gallons + EPSILON:
                break
            if stops[ahead].price <= stop.price:
                arrivals[ahead].extend(
                    _leave_with(stop, index, options, stop_overhead, gap, fuel_after=0.0)
                )
            else:
                arrivals[ahead].extend(
                    _leave_with(
                        stop,
                        index,
                        options,
                        stop_overhead,
                        vehicle.tank_gallons,
                        fuel_after=vehicle.tank_gallons - gap,
                    )
                )
    if finishes:
        return min(finishes, key=lambda arrival: arrival.cost)
    stranded_at = max(stop.mile for stop, reached in zip(stops, arrivals, strict=True) if reached)
    raise FuelUnreachable(
        f"The price list has no fuel station within {vehicle.range_miles:g} miles "
        f"after route mile {stranded_at:.0f}"
    )


def _pareto_by_fuel(arrivals: list[_Arrival]) -> list[_Arrival]:
    kept: list[_Arrival] = []
    for arrival in sorted(arrivals, key=lambda a: (-a.fuel, a.cost)):
        if not kept or arrival.cost < kept[-1].cost - EPSILON:
            kept.append(arrival)
    return kept[::-1]


def _leave_with[T](
    stop: FuelOption[T],
    index: int,
    arrivals: list[_Arrival],
    stop_overhead: float,
    level: float,
    fuel_after: float,
) -> list[_Arrival]:
    eligible = [arrival for arrival in arrivals if arrival.fuel <= level + EPSILON]
    if not eligible:
        return []
    best = min(eligible, key=lambda arrival: arrival.cost - arrival.fuel * stop.price)
    bought = max(0.0, level - best.fuel)
    overhead = stop_overhead if bought > EPSILON else 0.0
    return [
        _Arrival(
            cost=best.cost + bought * stop.price + overhead,
            fuel=fuel_after,
            stop_index=index,
            bought=bought,
            previous=best,
        )
    ]
