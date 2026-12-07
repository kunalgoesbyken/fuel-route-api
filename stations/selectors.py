from stations.models import FuelStation


def station_coordinates_in_bounds(
    south: float, west: float, north: float, east: float
) -> list[tuple[int, float, float]]:
    return list(
        FuelStation.objects.filter(
            latitude__range=(south, north), longitude__range=(west, east)
        ).values_list("id", "latitude", "longitude")
    )


def stations_by_id(ids: list[int]) -> dict[int, FuelStation]:
    return FuelStation.objects.in_bulk(ids)
