from decimal import Decimal

from django.db import models

PUMP_PRICE_STEP = Decimal("0.001")


def pump_price(price_per_gallon: Decimal) -> Decimal:
    return price_per_gallon.quantize(PUMP_PRICE_STEP)


class FuelStation(models.Model):
    opis_id = models.PositiveIntegerField(unique=True)
    name = models.CharField(max_length=200)
    address = models.CharField(max_length=300)
    city = models.CharField(max_length=120)
    state = models.CharField(max_length=2)
    rack_id = models.PositiveIntegerField()
    price_per_gallon = models.DecimalField(max_digits=10, decimal_places=8)
    latitude = models.FloatField()
    longitude = models.FloatField()

    class Meta:
        indexes = [models.Index(fields=["latitude", "longitude"])]

    def __str__(self) -> str:
        return f"{self.name} ({self.city}, {self.state})"

    @property
    def pump_price(self) -> Decimal:
        return pump_price(self.price_per_gallon)
