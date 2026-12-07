from dataclasses import dataclass
from enum import StrEnum

from core.errors import DomainError
from places.keys import place_key
from places.models import Place
from places.nominatim import geocode_us

NEARBY_PLACE_DEGREES = 0.3
STATE_CODE_LENGTH = 2


class LocationNotFound(DomainError):
    code = "location_not_found"


class LocationOutsideUSA(DomainError):
    code = "location_outside_usa"


class LocationSource(StrEnum):
    COORDINATES = "coordinates"
    GAZETTEER = "gazetteer"
    NOMINATIM = "nominatim"


@dataclass(frozen=True)
class Location:
    query: str
    label: str
    latitude: float
    longitude: float
    source: LocationSource

    @property
    def coordinates(self) -> tuple[float, float]:
        return self.latitude, self.longitude


def resolve_location(query: str) -> Location:
    text = " ".join(query.split())
    location = _from_coordinates(text) or _from_gazetteer(text) or _from_nominatim(text)
    if location is None:
        raise LocationNotFound(f"Could not find a US location for '{text}'")
    return location


def _from_coordinates(text: str) -> Location | None:
    parts = text.split(",")
    if len(parts) != 2:
        return None
    try:
        latitude, longitude = float(parts[0]), float(parts[1])
    except ValueError:
        return None
    nearest = _nearest_place(latitude, longitude)
    if nearest is None:
        raise LocationOutsideUSA(f"'{text}' is not inside the USA")
    label = f"{latitude:.5f}, {longitude:.5f} (near {nearest})"
    return Location(text, label, latitude, longitude, LocationSource.COORDINATES)


def _from_gazetteer(text: str) -> Location | None:
    city, separator, state = text.rpartition(",")
    state = state.strip().upper()
    if not separator or len(state) != STATE_CODE_LENGTH or not state.isalpha():
        return None
    if not Place.objects.filter(state=state).exists():
        raise LocationOutsideUSA(f"'{state}' in '{text}' is not a US state code")
    place = Place.objects.filter(key=place_key(city), state=state).first()
    if place is None:
        return None
    return Location(text, str(place), place.latitude, place.longitude, LocationSource.GAZETTEER)


def _from_nominatim(text: str) -> Location | None:
    match = geocode_us(text)
    if match is None:
        return None
    return Location(
        text,
        match["display_name"],
        float(match["lat"]),
        float(match["lon"]),
        LocationSource.NOMINATIM,
    )


def _nearest_place(latitude: float, longitude: float) -> Place | None:
    candidates = Place.objects.filter(
        latitude__range=(latitude - NEARBY_PLACE_DEGREES, latitude + NEARBY_PLACE_DEGREES),
        longitude__range=(longitude - NEARBY_PLACE_DEGREES, longitude + NEARBY_PLACE_DEGREES),
    )
    return min(
        candidates,
        key=lambda place: (place.latitude - latitude) ** 2 + (place.longitude - longitude) ** 2,
        default=None,
    )
