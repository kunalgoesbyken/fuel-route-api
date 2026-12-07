import csv
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from places.keys import place_key
from places.models import Place
from stations.models import FuelStation


class Command(BaseCommand):
    help = "Load the OPIS fuel price CSV, keep one row per station and geocode it by city."

    def add_arguments(self, parser) -> None:
        parser.add_argument("csv_path", nargs="?", type=Path, default=settings.FUEL_PRICES_FILE)

    def handle(self, *args, csv_path: Path, **options) -> None:
        us_states = set(Place.objects.values_list("state", flat=True).distinct())
        if not us_states:
            raise CommandError("The gazetteer is empty. Run `python manage.py load_places` first.")
        rows = self._cheapest_row_per_station(csv_path)
        us_rows = [row for row in rows if row["State"] in us_states]
        coordinates = self._geocode_cities(us_rows)
        stations = [
            self._station(row, coordinates[self._city_key(row)])
            for row in us_rows
            if self._city_key(row) in coordinates
        ]
        self._replace_stations(stations)
        unmatched = sorted(
            {
                f"{row['City']}, {row['State']}"
                for row in us_rows
                if self._city_key(row) not in coordinates
            }
        )
        skipped_cities = len(us_rows) - len(stations)
        self.stdout.write(
            f"Loaded {len(stations)} stations. Skipped {len(rows) - len(us_rows)} outside the USA "
            f"and {skipped_cities} in unknown cities: {', '.join(unmatched) or 'none'}"
        )

    def _cheapest_row_per_station(self, csv_path: Path) -> list[dict[str, str]]:
        cheapest: dict[str, dict[str, str]] = {}
        with csv_path.open(encoding="utf-8-sig", newline="") as source:
            for row in csv.DictReader(source):
                row = {field: value.strip() for field, value in row.items()}
                current = cheapest.get(row["OPIS Truckstop ID"])
                if current is None or Decimal(row["Retail Price"]) < Decimal(
                    current["Retail Price"]
                ):
                    cheapest[row["OPIS Truckstop ID"]] = row
        return list(cheapest.values())

    def _geocode_cities(self, rows: list[dict[str, str]]) -> dict[tuple[str, str], Place]:
        city_keys = {self._city_key(row) for row in rows}
        places = Place.objects.filter(key__in={key for key, _ in city_keys})
        return {
            (place.key, place.state): place
            for place in places
            if (place.key, place.state) in city_keys
        }

    def _city_key(self, row: dict[str, str]) -> tuple[str, str]:
        return place_key(row["City"]), row["State"]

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
