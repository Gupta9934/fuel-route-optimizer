"""Database models."""

from __future__ import annotations

from django.db import models


class FuelStation(models.Model):
    """
    Each truck stop or fuel station is loaded from a CSV. Its latitude and longitude are determined offline by geocoding the City + State, so no API calls are made at runtime.
    """

    opis_id = models.IntegerField(db_index=True)
    name = models.CharField(max_length=255)
    address = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=120, db_index=True)
    state = models.CharField(max_length=4, db_index=True)
    retail_price = models.FloatField(help_text="USD per gallon")
    latitude = models.FloatField()
    longitude = models.FloatField()

    class Meta:
        indexes = [
            models.Index(fields=["latitude", "longitude"]),
            models.Index(fields=["retail_price"]),
        ]
        verbose_name = "Fuel Station"

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        return f"{self.name} ({self.city}, {self.state}) @ ${self.retail_price:.3f}"
