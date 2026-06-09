"""
Geocoding service.

- Primary provider: Nominatim (free OpenStreetMap geocoding service), used only
  for origin and destination lookups.
- Fallback / fast-path: offline `data/us_cities.csv` lookup (City, ST → latitude/longitude),
  used when users enter a "City, ST" format or when Nominatim is unavailable.
- All results are cached using Django's LocMem cache to eliminate unnecessary
  network requests for repeated queries.
"""

from __future__ import annotations

import csv
import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import requests
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

US_STATE_CODES = {
    "AL",
    "AK",
    "AZ",
    "AR",
    "CA",
    "CO",
    "CT",
    "DE",
    "FL",
    "GA",
    "HI",
    "ID",
    "IL",
    "IN",
    "IA",
    "KS",
    "KY",
    "LA",
    "ME",
    "MD",
    "MA",
    "MI",
    "MN",
    "MS",
    "MO",
    "MT",
    "NE",
    "NV",
    "NH",
    "NJ",
    "NM",
    "NY",
    "NC",
    "ND",
    "OH",
    "OK",
    "OR",
    "PA",
    "RI",
    "SC",
    "SD",
    "TN",
    "TX",
    "UT",
    "VT",
    "VA",
    "WA",
    "WV",
    "WI",
    "WY",
    "DC",
}

# Approximate continental United States bounding box
# (Alaska and Hawaii included with a broader range for validation purposes).
US_BBOX = (18.0, -179.5, 72.0, -66.0)  # (min_lat, min_lon, max_lat, max_lon)


@dataclass(frozen=True)
class GeoPoint:
    lat: float
    lon: float
    label: str

    def as_dict(self) -> dict:
        return {
            "lat": self.lat,
            "lon": self.lon,
            "label": self.label,
        }


class GeocodingError(Exception):
    """Raised when geocoding cannot resolve a valid location."""


@lru_cache(maxsize=1)
def _city_db() -> dict[tuple[str, str], tuple[float, float]]:
    """
    Load `data/us_cities.csv` into a dictionary mapping:

        (city_lowercase, STATE_CODE) -> (latitude, longitude)
    """
    path = Path(settings.BASE_DIR) / "data" / "us_cities.csv"

    db: dict[tuple[str, str], tuple[float, float]] = {}

    if not path.exists():
        logger.warning(
            "us_cities.csv not found at %s — offline geocoder disabled",
            path,
        )
        return db

    with path.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            key = (
                row["CITY"].strip().lower(),
                row["STATE_CODE"].strip().upper(),
            )

            try:
                db.setdefault(
                    key,
                    (
                        float(row["LATITUDE"]),
                        float(row["LONGITUDE"]),
                    ),
                )
            except (KeyError, ValueError):
                continue

    logger.info("Offline city database loaded: %d cities", len(db))
    return db


def _in_us(lat: float, lon: float) -> bool:
    """Validate whether coordinates fall within the supported U.S. region."""
    mn_lat, mn_lon, mx_lat, mx_lon = US_BBOX
    return mn_lat <= lat <= mx_lat and mn_lon <= lon <= mx_lon


@lru_cache(maxsize=1)
def _city_list() -> list[str]:
    """Return a sorted, deduplicated list of 'City, ST' labels for autocomplete."""
    labels = {f"{city.title()}, {state}" for (city, state) in _city_db().keys()}
    return sorted(labels)


def suggest_cities(query: str, limit: int = 12) -> list[str]:
    """
    Return autocomplete suggestions.

    Prefix matches (city names starting with the query) are prioritized,
    followed by partial matches. Matching is case-insensitive.

    Returns an empty list for queries shorter than two characters.
    """
    q = (query or "").strip().lower()

    if len(q) < 2:
        return []

    starts: list[str] = []
    contains: list[str] = []

    for label in _city_list():
        name = label.split(",", 1)[0].lower()

        if name.startswith(q):
            starts.append(label)
        elif q in name:
            contains.append(label)

    return (starts + contains)[:limit]


def _try_offline(query: str) -> GeoPoint | None:
    """
    Attempt to resolve a location using the offline city database.

    Supported format:
        City, ST
    """
    if "," not in query:
        return None

    city, _, state = query.rpartition(",")

    state = state.strip().upper()
    city = city.strip().lower()

    if state not in US_STATE_CODES or not city:
        return None

    hit = _city_db().get((city, state))

    if hit:
        return GeoPoint(
            hit[0],
            hit[1],
            f"{city.title()}, {state}",
        )

    return None


def _try_nominatim(query: str) -> GeoPoint | None:
    """Attempt geocoding using the Nominatim API."""
    url = f"{settings.NOMINATIM_BASE_URL}/search"

    params = {
        "q": query,
        "format": "json",
        "limit": 1,
        "countrycodes": "us",
        "addressdetails": 0,
    }

    headers = {
        "User-Agent": settings.NOMINATIM_USER_AGENT,
    }

    resp = requests.get(
        url,
        params=params,
        headers=headers,
        timeout=settings.HTTP_TIMEOUT_SECONDS,
    )

    resp.raise_for_status()

    data = resp.json()

    if not data:
        return None

    top = data[0]

    return GeoPoint(
        float(top["lat"]),
        float(top["lon"]),
        top.get("display_name", query),
    )


def geocode(query: str) -> GeoPoint:
    """
    Convert a free-text location into latitude/longitude coordinates within
    the United States.

    Resolution order:
        1. Cache lookup
        2. Offline lookup ("City, ST")
        3. Nominatim geocoding service
        4. Offline lookup fallback

    Raises:
        GeocodingError:
            - If the location cannot be resolved.
            - If the resolved location is outside the United States.
    """
    query = (query or "").strip()

    if not query:
        raise GeocodingError("Location cannot be empty.")

    cache_key = f"geo:{query.lower()}"

    cached = cache.get(cache_key)
    if cached:
        return GeoPoint(**cached)

    point: GeoPoint | None = _try_offline(query)

    if point is None:
        try:
            point = _try_nominatim(query)

        except requests.RequestException as exc:
            logger.warning(
                "Nominatim error for %r: %s",
                query,
                exc,
            )

            # Retry using the offline database as a fallback.
            point = _try_offline(query)

    if point is None:
        raise GeocodingError(f"Unable to locate '{query}' within the United States.")

    if not _in_us(point.lat, point.lon):
        raise GeocodingError(
            f"'{query}' appears to be outside the United States. "
            "Only U.S. locations are supported."
        )

    cache.set(cache_key, point.as_dict())

    return point
