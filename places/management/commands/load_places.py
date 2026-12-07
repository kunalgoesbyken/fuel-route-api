import csv
import gzip
from itertools import batched

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from places.models import Place

BATCH_SIZE = 5000


class Command(BaseCommand):
    help = "Load the US place gazetteer used to geocode station cities and city inputs."

    @transaction.atomic
    def handle(self, *args, **options) -> None:
        Place.objects.all().delete()
        with gzip.open(settings.PLACES_FILE, "rt", encoding="utf-8", newline="") as source:
            places = (
                Place(
                    key=row["key"],
                    state=row["state"],
                    name=row["name"],
                    latitude=float(row["latitude"]),
                    longitude=float(row["longitude"]),
                    population=int(row["population"]),
                )
                for row in csv.DictReader(source)
            )
            for batch in batched(places, BATCH_SIZE):
                Place.objects.bulk_create(batch)
        self.stdout.write(f"Loaded {Place.objects.count()} place keys")
