from decimal import Decimal

from places.services import Location
from trips.services import FuelStop, StartingFuel, TripPlan

COORDINATE_DECIMALS = 5
STATION_LOCATION_PRECISION = "city_center"


def trip_payload(plan: TripPlan, map_url: str) -> dict:
    total_gallons = plan.total_gallons
    stops = [_stop(number, stop) for number, stop in enumerate(plan.stops, start=1)]
    return {
        "start": _location(plan.start),
        "finish": _location(plan.finish),
        "route": {
            "distance_miles": round(plan.distance_miles, 1),
            "duration_hours": round(plan.route.duration_seconds / 3600, 2),
            "source": plan.route.source,
        },
        "vehicle": {
            "range_miles": plan.rules.vehicle.range_miles,
            "miles_per_gallon": plan.rules.vehicle.miles_per_gallon,
            "tank_gallons": plan.rules.vehicle.tank_gallons,
        },
        "planning": {
            "starts_with_empty_tank": plan.starting_fuel is None,
            "corridor_miles": plan.rules.corridor_miles,
            "planning_range_miles": plan.rules.planning_range_miles,
            "stop_overhead_dollars": plan.rules.stop_overhead_dollars,
        },
        "starting_fuel": _starting_fuel(plan.starting_fuel),
        "fuel_stops": stops,
        "totals": {
            "stops": len(plan.stops),
            "gallons": round(total_gallons, 2),
            "fuel_cost": plan.total_cost,
            "average_price_per_gallon": _average_price(plan.total_cost, total_gallons),
        },
        "map": {"url": map_url, "geojson": _geojson(plan, stops)},
    }


def _location(location: Location) -> dict:
    return {
        "query": location.query,
        "label": location.label,
        "latitude": round(location.latitude, COORDINATE_DECIMALS),
        "longitude": round(location.longitude, COORDINATE_DECIMALS),
        "source": location.source,
    }


def _stop(number: int, fuel_stop: FuelStop) -> dict:
    station = fuel_stop.route_station.station
    return {
        "number": number,
        "opis_id": station.opis_id,
        "name": station.name,
        "address": station.address,
        "city": station.city,
        "state": station.state,
        "latitude": round(station.latitude, COORDINATE_DECIMALS),
        "longitude": round(station.longitude, COORDINATE_DECIMALS),
        "price_per_gallon": station.pump_price,
        "route_mile": round(fuel_stop.route_station.route_mile, 1),
        "off_route_miles": round(fuel_stop.route_station.off_route_miles, 1),
        "location_precision": STATION_LOCATION_PRECISION,
        "gallons": fuel_stop.gallons,
        "cost": fuel_stop.cost,
    }


def _starting_fuel(starting_fuel: StartingFuel | None) -> dict | None:
    if starting_fuel is None:
        return None
    return {
        "gallons": starting_fuel.gallons,
        "price_per_gallon": starting_fuel.price.price_per_gallon,
        "cost": starting_fuel.cost,
        "priced_from_stations": starting_fuel.price.reference_stations,
        "farthest_station_miles": round(starting_fuel.price.farthest_station_miles, 1),
    }


def _average_price(total_cost: Decimal, total_gallons: float) -> Decimal | None:
    if total_gallons <= 0:
        return None
    return round(total_cost / Decimal(str(total_gallons)), 3)


def _geojson(plan: TripPlan, stops: list[dict]) -> dict:
    line = [
        [round(lon, COORDINATE_DECIMALS), round(lat, COORDINATE_DECIMALS)]
        for lat, lon in plan.path.tolist()
    ]
    points = [
        _point(
            plan.start.longitude, plan.start.latitude, {"kind": "start", "label": plan.start.label}
        ),
        _point(
            plan.finish.longitude,
            plan.finish.latitude,
            {"kind": "finish", "label": plan.finish.label},
        ),
        *(
            _point(stop["longitude"], stop["latitude"], {"kind": "fuel_stop", **stop})
            for stop in stops
        ),
    ]
    route = {
        "type": "Feature",
        "geometry": {"type": "LineString", "coordinates": line},
        "properties": {"kind": "route", "distance_miles": round(plan.distance_miles, 1)},
    }
    return {"type": "FeatureCollection", "features": [route, *points]}


def _point(longitude: float, latitude: float, properties: dict) -> dict:
    return {
        "type": "Feature",
        "geometry": {
            "type": "Point",
            "coordinates": [
                round(longitude, COORDINATE_DECIMALS),
                round(latitude, COORDINATE_DECIMALS),
            ],
        },
        "properties": properties,
    }
