from places.models import Place


def place_by_key(key: str, state: str) -> Place | None:
    return Place.objects.filter(key=key, state=state).first()


def is_known_state(state: str) -> bool:
    return Place.objects.filter(state=state).exists()


def places_in_box(latitude: float, longitude: float, degrees: float) -> list[Place]:
    return list(
        Place.objects.filter(
            latitude__range=(latitude - degrees, latitude + degrees),
            longitude__range=(longitude - degrees, longitude + degrees),
        )
    )
