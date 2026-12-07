import csv
import statistics
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import numpy as np
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from places.keys import place_key
from places.models import Place
from places.selectors import known_states, places_by_keys
from routing.geometry import haversine_miles
from stations.models import FuelStation

PRICE_STEP = Decimal("0.00000001")
SAME_TOWN_MILES = 10.0
MIN_RACK_ANCHORS = 3

CityKey = tuple[str, str]


class Command(BaseCommand):
    help = "Load the OPIS fuel price CSV, keep one row per station and geocode it by city."

    def add_arguments(self, parser) -> None:
        parser.add_argument("csv_path", nargs="?", type=Path, default=settings.FUEL_PRICES_FILE)

    def handle(self, *args, csv_path: Path, **options) -> None:
        us_states = known_states()
        if not us_states:
            raise CommandError("The gazetteer is empty. Run `python manage.py load_places` first.")
        rows = self._one_row_per_station(csv_path)
        us_rows = [row for row in rows if row["State"] in us_states]
        candidates = self._town_candidates(us_rows)
        located = [row for row in us_rows if _city_key(row) in candidates]
        places = self._pick_towns(located, candidates)
        self._replace_stations(
            [self._station(row, place) for row, place in zip(located, places, strict=True)]
        )
        unmatched = sorted(
            {f"{row['City']}, {row['State']}" for row in us_rows}
            - {f"{row['City']}, {row['State']}" for row in located}
        )
        self.stdout.write(
            f"Loaded {len(located)} stations. Skipped {len(rows) - len(us_rows)} outside the USA "
            f"and {len(us_rows) - len(located)} in unknown towns: {', '.join(unmatched) or 'none'}"
        )

    def _one_row_per_station(self, csv_path: Path) -> list[dict[str, str]]:
        by_station: dict[str, list[dict[str, str]]] = defaultdict(list)
        with csv_path.open(encoding="utf-8-sig", newline="") as source:
            for row in csv.DictReader(source):
                row = {field: value.strip() for field, value in row.items()}
                by_station[row["OPIS Truckstop ID"]].append(row)
        return [rows[0] | {"Retail Price": str(_mean_price(rows))} for rows in by_station.values()]

    def _town_candidates(self, rows: list[dict[str, str]]) -> dict[CityKey, list[Place]]:
        wanted = {_city_key(row) for row in rows}
        candidates: dict[CityKey, list[Place]] = defaultdict(list)
        for place in places_by_keys(key for key, _ in wanted):
            if (place.key, place.state) in wanted:
                candidates[(place.key, place.state)].append(place)
        return candidates

    def _pick_towns(
        self, rows: list[dict[str, str]], candidates: dict[CityKey, list[Place]]
    ) -> list[Place]:
        most_populous = [max(candidates[_city_key(row)], key=_population) for row in rows]
        settled = [_is_one_town(candidates[_city_key(row)]) for row in rows]
        rack_centers = _rack_centers(
            (row["Rack ID"], place)
            for row, place, is_settled in zip(rows, most_populous, settled, strict=True)
            if is_settled
        )
        return [
            place
            if is_settled or row["Rack ID"] not in rack_centers
            else _nearest(candidates[_city_key(row)], rack_centers[row["Rack ID"]])
            for row, place, is_settled in zip(rows, most_populous, settled, strict=True)
        ]

    def _station(self, row: dict[str, str], place: Place) -> FuelStation:
        return FuelStation(
            opis_id=int(row["OPIS Truckstop ID"]),
            name=row["Truckstop Name"],
            address=row["Address"],
            city=row["City"],
            state=row["State"],
            rack_id=int(row["Rack ID"]),
            price_per_gallon=Decimal(row["Retail Price"]),
            latitude=place.latitude,
            longitude=place.longitude,
        )

    @transaction.atomic
    def _replace_stations(self, stations: list[FuelStation]) -> None:
        FuelStation.objects.all().delete()
        FuelStation.objects.bulk_create(stations, batch_size=1000)


def _city_key(row: dict[str, str]) -> CityKey:
    return place_key(row["City"]), row["State"]


def _mean_price(rows: list[dict[str, str]]) -> Decimal:
    prices = [Decimal(row["Retail Price"]) for row in rows]
    return (sum(prices, Decimal(0)) / len(prices)).quantize(PRICE_STEP)


def _population(place: Place) -> int:
    return place.population


def _is_one_town(places: list[Place]) -> bool:
    first = places[0]
    spread = haversine_miles(
        np.full(len(places), first.latitude),
        np.full(len(places), first.longitude),
        np.array([place.latitude for place in places]),
        np.array([place.longitude for place in places]),
    )
    return bool(spread.max() <= SAME_TOWN_MILES)


def _rack_centers(anchors) -> dict[str, tuple[float, float]]:
    by_rack: dict[str, list[Place]] = defaultdict(list)
    for rack_id, place in anchors:
        by_rack[rack_id].append(place)
    return {
        rack_id: (
            statistics.median(place.latitude for place in places),
            statistics.median(place.longitude for place in places),
        )
        for rack_id, places in by_rack.items()
        if len(places) >= MIN_RACK_ANCHORS
    }


def _nearest(places: list[Place], center: tuple[float, float]) -> Place:
    distances = haversine_miles(
        np.array([place.latitude for place in places]),
        np.array([place.longitude for place in places]),
        np.full(len(places), center[0]),
        np.full(len(places), center[1]),
    )
    return places[int(distances.argmin())]
