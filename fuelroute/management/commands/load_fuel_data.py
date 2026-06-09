"""
Management command: Loads fuel price data from a CSV file.

    python manage.py load_fuel_data

Steps:
  * Load `data/us_cities.csv` as a (City, ST) -> lat/lng lookup table.
  * Read the fuel prices CSV, filter US states, remove duplicates (same OPIS id +
    same city), and geocode using offline City+State lookup.
  * Bulk insert FuelStation rows.

No external API calls — everything is processed offline.
"""

from __future__ import annotations

import csv
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from fuelroute.models import FuelStation
from fuelroute.services.geocoding import US_STATE_CODES, _city_db


class Command(BaseCommand):
    help = "Loads fuel price CSV into the database using offline geocoding."

    def add_arguments(self, parser):
        parser.add_argument(
            "--csv",
            default=str(
                Path(settings.BASE_DIR) / "data" / "fuel-prices-for-be-assessment.csv"
            ),
            help="Path to the fuel prices CSV file.",
        )
        parser.add_argument(
            "--clear",
            action="store_true",
            help="Delete existing rows before loading new data.",
        )

    def handle(self, *args, **opts):
        csv_path = Path(opts["csv"])
        if not csv_path.exists():
            raise CommandError(f"CSV not found: {csv_path}")

        city_db = _city_db()
        if not city_db:
            raise CommandError(
                "Offline city database (data/us_cities.csv) is not loaded."
            )

        if opts["clear"]:
            deleted, _ = FuelStation.objects.all().delete()
            self.stdout.write(self.style.WARNING(f"Cleared {deleted} existing rows."))

        seen: set[tuple[str, str, str]] = set()
        to_create: list[FuelStation] = []
        skipped_non_us = skipped_dup = skipped_geo = 0

        with csv_path.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                state = row["State"].strip().upper()
                city = row["City"].strip()

                if state not in US_STATE_CODES:
                    skipped_non_us += 1
                    continue

                dedup_key = (row["OPIS Truckstop ID"].strip(), city.lower(), state)
                if dedup_key in seen:
                    skipped_dup += 1
                    continue
                seen.add(dedup_key)

                latlon = city_db.get((city.lower(), state))
                if latlon is None:
                    skipped_geo += 1
                    continue

                try:
                    price = float(row["Retail Price"])
                except ValueError:
                    skipped_geo += 1
                    continue

                to_create.append(
                    FuelStation(
                        opis_id=int(row["OPIS Truckstop ID"]),
                        name=row["Truckstop Name"].strip(),
                        address=row["Address"].strip(),
                        city=city,
                        state=state,
                        retail_price=price,
                        latitude=latlon[0],
                        longitude=latlon[1],
                    )
                )

        with transaction.atomic():
            FuelStation.objects.bulk_create(to_create, batch_size=1000)

        self.stdout.write(
            self.style.SUCCESS(
                f"Loaded {len(to_create)} stations. "
                f"(skipped: non-US={skipped_non_us}, duplicates={skipped_dup}, geocode-miss={skipped_geo})"
            )
        )
