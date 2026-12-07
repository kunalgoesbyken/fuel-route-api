import csv
import gzip
import io
import zipfile
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from places.keys import place_key

LIVING_PLACE_CODES = {
    "PPL",
    "PPLA",
    "PPLA2",
    "PPLA3",
    "PPLA4",
    "PPLC",
    "PPLF",
    "PPLG",
    "PPLL",
    "PPLR",
    "PPLS",
    "PPLX",
}


class Command(BaseCommand):
    help = "Build data/us_places.csv.gz from the GeoNames US.zip dump."

    def add_arguments(self, parser) -> None:
        parser.add_argument("geonames_zip", type=Path)

    def handle(self, *args, geonames_zip: Path, **options) -> None:
        places = self._read_places(geonames_zip)
        with gzip.open(settings.PLACES_FILE, "wt", encoding="utf-8", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(["key", "state", "name", "latitude", "longitude", "population"])
            writer.writerows(sorted(places.values()))
        self.stdout.write(f"Wrote {len(places)} place keys to {settings.PLACES_FILE}")

    def _read_places(self, geonames_zip: Path) -> dict[tuple[str, str], tuple]:
        places: dict[tuple[str, str], tuple] = {}
        with zipfile.ZipFile(geonames_zip).open("US.txt") as raw:
            for line in io.TextIOWrapper(raw, encoding="utf-8"):
                fields = line.rstrip("\n").split("\t")
                if fields[6] != "P" or fields[7] not in LIVING_PLACE_CODES:
                    continue
                name, state, population = fields[1], fields[10], int(fields[14] or 0)
                aliases = {
                    name,
                    fields[2],
                    *(alias for alias in fields[3].split(",") if alias.isascii()),
                }
                for alias in aliases:
                    key = place_key(alias)
                    current = places.get((key, state))
                    if key and (current is None or population > current[5]):
                        places[(key, state)] = (key, state, name, fields[4], fields[5], population)
        return places
