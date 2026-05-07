from django.db import models


class FuelStation(models.Model):
    """
    Fuel station data loaded from _price.csv.
    Table name: spotter_fuel_data
    The 'location' PostGIS column is managed via a raw SQL migration.
    """

    class Meta:
        db_table = "spotter_fuel_data"

    opis_id = models.IntegerField(unique=True)
    name = models.CharField(max_length=255)
    address = models.CharField(max_length=255, blank=True, default="")
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=10)
    price = models.DecimalField(max_digits=6, decimal_places=3)
    latitude = models.FloatField()
    longitude = models.FloatField()

    def __str__(self):
        return f"{self.name} ({self.state}) — ${self.price}"
