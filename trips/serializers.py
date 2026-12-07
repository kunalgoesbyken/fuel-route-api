from decimal import Decimal

from rest_framework import serializers

from places.services import Location
from trips.services import FuelStop, TripPlan

COORDINATE_DECIMALS = 5


class TripQuerySerializer(serializers.Serializer):
    start = serializers.CharField(max_length=200)
    finish = serializers.CharField(max_length=200)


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
            "range_miles": plan.vehicle.range_miles,
            "miles_per_gallon": plan.vehicle.miles_per_gallon,
            "tank_gallons": plan.vehicle.tank_gallons,
        },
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
    station = fuel_stop.location.station
    return {
        "number": number,
        "opis_id": station.opis_id,
        "name": station.name,
        "address": station.address,
        "city": station.city,
        "state": station.state,
        "latitude": round(station.latitude, COORDINATE_DECIMALS),
        "longitude": round(station.longitude, COORDINATE_DECIMALS),
        "price_per_gallon": round(station.price_per_gallon, 3),
        "route_mile": round(fuel_stop.location.route_mile, 1),
        "off_route_miles": round(fuel_stop.location.off_route_miles, 1),
        "gallons": round(fuel_stop.gallons, 2),
        "cost": fuel_stop.cost,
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
