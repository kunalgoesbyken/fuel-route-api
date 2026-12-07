import math
from dataclasses import dataclass
from enum import StrEnum

from core.errors import DomainError
from places.keys import place_key
from places.nominatim import geocode_us
from places.selectors import is_known_state, place_by_key, place_coordinates_in_box

NEARBY_PLACE_DEGREES = 0.3
STATE_CODE_LENGTH = 2
US_COUNTRY_NAMES = {"us", "usa", "u.s.", "u.s.a.", "united states", "united states of america"}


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
    text = _without_country(" ".join(query.split()))
    location = _from_coordinates(text) or _from_gazetteer(text) or _from_nominatim(text)
    if location is None:
        raise LocationNotFound(f"Could not find a US location for '{text}'")
    return location


def _without_country(text: str) -> str:
    head, separator, country = text.rpartition(",")
    if separator and country.strip().casefold() in US_COUNTRY_NAMES:
        return head.strip()
    return text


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
    name, state = nearest
    label = f"{latitude:.5f}, {longitude:.5f} (near {name}, {state})"
    return Location(text, label, latitude, longitude, LocationSource.COORDINATES)


def _from_gazetteer(text: str) -> Location | None:
    city, separator, state = text.rpartition(",")
    state = state.strip().upper()
    if not separator or len(state) != STATE_CODE_LENGTH or not state.isalpha():
        return None
    if not is_known_state(state):
        raise LocationOutsideUSA(f"'{state}' in '{text}' is not a US state code")
    place = place_by_key(place_key(city), state)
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


def _nearest_place(latitude: float, longitude: float) -> tuple[str, str] | None:
    longitude_scale = math.cos(math.radians(latitude))
    nearest = min(
        place_coordinates_in_box(latitude, longitude, NEARBY_PLACE_DEGREES),
        key=lambda place: (
            (place[2] - latitude) ** 2 + ((place[3] - longitude) * longitude_scale) ** 2
        ),
        default=None,
    )
    return None if nearest is None else (nearest[0], nearest[1])
