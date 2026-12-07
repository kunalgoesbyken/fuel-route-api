from decimal import Decimal

from stations.models import FuelStation

StationPoint = tuple[int, float, float, Decimal]


def station_points_in_bounds(
    south: float, west: float, north: float, east: float
) -> list[StationPoint]:
    return list(
        FuelStation.objects.filter(
            latitude__range=(south, north), longitude__range=(west, east)
        ).values_list("id", "latitude", "longitude", "price_per_gallon")
    )


def station_points() -> list[StationPoint]:
    return list(FuelStation.objects.values_list("id", "latitude", "longitude", "price_per_gallon"))


def stations_by_id(ids: list[int]) -> dict[int, FuelStation]:
    return FuelStation.objects.in_bulk(ids)
