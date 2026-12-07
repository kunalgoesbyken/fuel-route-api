from collections.abc import Iterable

from places.models import Place


def place_by_key(key: str, state: str) -> Place | None:
    return Place.objects.filter(key=key, state=state).order_by("-population").first()


def places_by_keys(keys: Iterable[str]) -> list[Place]:
    return list(Place.objects.filter(key__in=set(keys)))


def known_states() -> set[str]:
    return set(Place.objects.values_list("state", flat=True).distinct())


def is_known_state(state: str) -> bool:
    return Place.objects.filter(state=state).exists()


def place_coordinates_in_box(
    latitude: float, longitude: float, degrees: float
) -> list[tuple[str, str, float, float]]:
    return list(
        Place.objects.filter(
            latitude__range=(latitude - degrees, latitude + degrees),
            longitude__range=(longitude - degrees, longitude + degrees),
        ).values_list("name", "state", "latitude", "longitude")
    )
