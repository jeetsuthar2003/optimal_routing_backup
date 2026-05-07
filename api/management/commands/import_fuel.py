"""
Management command: import_fuel
Loads fuel_price_cleaned.csv into spotter_fuel_data.
Also creates/updates the PostGIS location column and spatial index.

Usage:
    python manage.py import_fuel
    python manage.py import_fuel --csv /path/to/custom.csv
"""
import csv
import os
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

BASE_DIR = Path(__file__).resolve().parent.parent.parent.parent  # project root


class Command(BaseCommand):
    help = "Import fuel stations from fuel_price_cleaned.csv into spotter_fuel_data"

    def add_arguments(self, parser):
        parser.add_argument(
            "--csv",
            type=str,
            default=str(BASE_DIR / "fuel_price_cleaned.csv"),
            help="Path to the CSV file (default: <project_root>/fuel_price_cleaned.csv)",
        )

    def handle(self, *args, **options):
        csv_path = options["csv"]
        if not os.path.exists(csv_path):
            raise CommandError(f"CSV file not found: {csv_path}")

        self.stdout.write(f"Reading: {csv_path}")

        # ── Ensure table and PostGIS extension exist ──────────────────────
        with connection.cursor() as cur:
            # Enable PostGIS (idempotent)
            try:
                cur.execute("CREATE EXTENSION IF NOT EXISTS postgis;")
                self.stdout.write("✔ PostGIS extension ready")
            except Exception as e:
                self.stdout.write(self.style.WARNING(f"PostGIS extension note: {e}"))

            # Create table if it doesn't exist (minimal schema)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS spotter_fuel_data (
                    id      BIGSERIAL PRIMARY KEY,
                    opis_id INTEGER UNIQUE NOT NULL,
                    name    VARCHAR(255) NOT NULL DEFAULT '',
                    address VARCHAR(255) NOT NULL DEFAULT '',
                    city    VARCHAR(100) NOT NULL DEFAULT '',
                    state   VARCHAR(10)  NOT NULL DEFAULT '',
                    price   NUMERIC(6,3) NOT NULL
                );
            """)
            self.stdout.write("✔ Table spotter_fuel_data ready")

            # Add latitude column if missing
            cur.execute("""
                SELECT column_name FROM information_schema.columns
                WHERE table_name = 'spotter_fuel_data' AND column_name = 'latitude';
            """)
            if not cur.fetchone():
                cur.execute("ALTER TABLE spotter_fuel_data ADD COLUMN latitude DOUBLE PRECISION;")
                self.stdout.write("✔ Added latitude column")

            # Add longitude column if missing
            cur.execute("""
                SELECT column_name FROM information_schema.columns
                WHERE table_name = 'spotter_fuel_data' AND column_name = 'longitude';
            """)
            if not cur.fetchone():
                cur.execute("ALTER TABLE spotter_fuel_data ADD COLUMN longitude DOUBLE PRECISION;")
                self.stdout.write("✔ Added longitude column")

            # Add PostGIS location column if not present
            cur.execute("""
                SELECT column_name
                FROM information_schema.columns
                WHERE table_name = 'spotter_fuel_data'
                  AND column_name = 'location';
            """)
            if not cur.fetchone():
                cur.execute("""
                    ALTER TABLE spotter_fuel_data
                    ADD COLUMN location geometry(Point, 4326);
                """)
                self.stdout.write("✔ Added PostGIS location column")

            # Create spatial index if not present
            cur.execute("""
                SELECT indexname FROM pg_indexes
                WHERE tablename = 'spotter_fuel_data'
                  AND indexname = 'spotter_fuel_data_location_gist';
            """)
            if not cur.fetchone():
                cur.execute("""
                    CREATE INDEX spotter_fuel_data_location_gist
                    ON spotter_fuel_data
                    USING GIST (location);
                """)
                self.stdout.write("✔ Created spatial GIST index")

        # ── Read CSV ───────────────────────────────────────────────────────
        rows = []
        skipped = 0
        with open(csv_path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                try:
                    opis_id   = int(float(row["OPIS Truckstop ID"]))
                    name      = row.get("Truckstop Name", "").strip()
                    address   = row.get("Address", "").strip()
                    city      = row.get("City", "").strip()
                    state     = row.get("State", "").strip()
                    price     = float(row["Retail Price"])
                    latitude  = float(row["latitude"])
                    longitude = float(row["longitude"])
                    rows.append((opis_id, name, address, city, state, price, latitude, longitude))
                except (ValueError, KeyError) as e:
                    skipped += 1
                    self.stdout.write(self.style.WARNING(f"Skipping row: {e}"))

        self.stdout.write(f"Parsed {len(rows)} stations ({skipped} skipped)")

        # ── Bulk upsert in batches ──────────────────────────────────────────
        BATCH_SIZE = 500
        total_rows = len(rows)
        
        with transaction.atomic():
            with connection.cursor() as cur:
                upsert_sql = """
                    INSERT INTO spotter_fuel_data
                        (opis_id, name, address, city, state, price, latitude, longitude, location)
                    VALUES
                        (%s, %s, %s, %s, %s, %s, %s, %s,
                         ST_SetSRID(ST_MakePoint(%s, %s), 4326))
                    ON CONFLICT (opis_id) DO UPDATE SET
                        name      = EXCLUDED.name,
                        address   = EXCLUDED.address,
                        city      = EXCLUDED.city,
                        state     = EXCLUDED.state,
                        price     = EXCLUDED.price,
                        latitude  = EXCLUDED.latitude,
                        longitude = EXCLUDED.longitude,
                        location  = EXCLUDED.location;
                """
                
                for i in range(0, total_rows, BATCH_SIZE):
                    batch_rows = rows[i : i + BATCH_SIZE]
                    batch_fixed = [
                        (r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[7], r[6])
                        for r in batch_rows
                    ]
                    cur.executemany(upsert_sql, batch_fixed)
                    self.stdout.write(f"Imported {min(i + BATCH_SIZE, total_rows)} / {total_rows} rows...")

        self.stdout.write(
            self.style.SUCCESS(
                f"✔ Successfully imported/updated {len(rows)} stations into spotter_fuel_data"
            )
        )
