from django.db import models


class Place(models.Model):
    key = models.CharField(max_length=120)
    state = models.CharField(max_length=2, db_index=True)
    name = models.CharField(max_length=200)
    latitude = models.FloatField()
    longitude = models.FloatField()
    population = models.PositiveBigIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["key", "state"], name="unique_place_key")]
        indexes = [models.Index(fields=["latitude", "longitude"])]

    def __str__(self) -> str:
        return f"{self.name}, {self.state}"
