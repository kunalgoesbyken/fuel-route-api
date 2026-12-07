import csv
import gzip
import io
import zipfile
from collections import defaultdict
from enum import IntEnum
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

SECTION_CODE = "PPLX"


class MatchTier(IntEnum):
    TOWN = 0
    SECTION = 1
    ALIAS = 2


class Command(BaseCommand):
    help = "Build data/us_places.csv.gz from the GeoNames US.zip dump."

    def add_arguments(self, parser) -> None:
        parser.add_argument("geonames_zip", type=Path)

    def handle(self, *args, geonames_zip: Path, **options) -> None:
        rows = self._read_places(geonames_zip)
        with gzip.open(settings.PLACES_FILE, "wt", encoding="utf-8", newline="") as output:
            writer = csv.writer(output)
            writer.writerow(["key", "state", "name", "latitude", "longitude", "population"])
            writer.writerows(sorted(rows))
        self.stdout.write(f"Wrote {len(rows)} places to {settings.PLACES_FILE}")

    def _read_places(self, geonames_zip: Path) -> list[tuple]:
        candidates: dict[tuple[str, str], dict[MatchTier, list[tuple]]] = defaultdict(
            lambda: defaultdict(list)
        )
        with zipfile.ZipFile(geonames_zip).open("US.txt") as raw:
            for line in io.TextIOWrapper(raw, encoding="utf-8"):
                fields = line.rstrip("\n").split("\t")
                if fields[6] != "P" or fields[7] not in LIVING_PLACE_CODES:
                    continue
                name, state = fields[1], fields[10]
                row = (name, fields[4], fields[5], int(fields[14] or 0))
                own_keys = {place_key(name), place_key(fields[2])} - {""}
                own_tier = MatchTier.SECTION if fields[7] == SECTION_CODE else MatchTier.TOWN
                for key in own_keys:
                    candidates[(key, state)][own_tier].append(row)
                for alias in fields[3].split(","):
                    key = place_key(alias) if alias.isascii() else ""
                    if key and key not in own_keys:
                        candidates[(key, state)][MatchTier.ALIAS].append(row)
        return [
            (key, state, *row)
            for (key, state), tiers in candidates.items()
            for row in _best_tier(tiers)
        ]


def _best_tier(tiers: dict[MatchTier, list[tuple]]) -> list[tuple]:
    tier = min(tiers)
    if tier == MatchTier.ALIAS:
        return [max(tiers[tier], key=lambda row: row[3])]
    return tiers[tier]
