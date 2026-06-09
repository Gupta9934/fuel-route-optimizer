"""
Routing service for the OSRM public server.

Design goal: make exactly one external routing request per route lookup.
The response (geometry and distance) is cached using rounded coordinates,
so repeated requests for the same route can be served directly from cache
without any additional network calls.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np
import requests
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

METERS_PER_MILE = 1609.344


@dataclass
class Route:
    coords: np.ndarray  # (N, 2) [lat, lon]
    distance_miles: float
    duration_seconds: float

    def geojson(self) -> dict:
        """Return coordinates in [lon, lat] order for Leaflet/GeoJSON."""
        return {
            "type": "LineString",
            "coordinates": [[float(lon), float(lat)] for lat, lon in self.coords],
        }

    def bbox(self) -> list[float]:
        lats, lons = self.coords[:, 0], self.coords[:, 1]
        return [
            float(lons.min()),
            float(lats.min()),
            float(lons.max()),
            float(lats.max()),
        ]


class RoutingError(Exception):
    """Raised when route generation fails."""


def _request_osrm(coord_str: str) -> dict:
    """
    Attempt the primary OSRM server first, then any configured fallback servers,
    retrying each one multiple times if necessary.

    The public OSRM demo service is shared and may occasionally be slow or
    unavailable. Instead of failing immediately on a timeout, this function
    retries requests and falls back to alternative servers before giving up.
    """
    params = {
        "overview": "full",
        "geometries": "geojson",
        "alternatives": "false",
        "steps": "false",
    }

    servers = [
        settings.OSRM_BASE_URL,
        *getattr(settings, "OSRM_FALLBACK_URLS", []),
    ]
    retries = getattr(settings, "OSRM_RETRIES", 2)

    last_exc: Exception | None = None

    for base in servers:
        url = f"{base.rstrip('/')}/route/v1/driving/{coord_str}"

        for attempt in range(1, retries + 1):
            try:
                resp = requests.get(
                    url,
                    params=params,
                    timeout=settings.HTTP_TIMEOUT_SECONDS,
                )
                resp.raise_for_status()
                return resp.json()

            except requests.RequestException as exc:
                last_exc = exc
                logger.warning(
                    "OSRM %s attempt %d/%d failed: %s",
                    base,
                    attempt,
                    retries,
                    exc,
                )

    raise RoutingError(
        "Unable to reach the routing service. The free OSRM demo server may "
        "currently be busy or rate-limited. Please try again in a few seconds. "
        f"(last error: {last_exc})"
    )


def get_route(
    start_lat: float,
    start_lon: float,
    end_lat: float,
    end_lon: float,
) -> Route:
    """
    Retrieve a driving route from OSRM.

    The result is cached to avoid duplicate network requests for the same
    route. If the primary routing server is unavailable, retries and fallback
    servers are used automatically.

    Parameters:
        start_lat: Starting latitude
        start_lon: Starting longitude
        end_lat: Destination latitude
        end_lon: Destination longitude

    Returns:
        Route object containing route geometry, distance, and duration.

    Notes:
        - overview=full returns the complete route geometry.
        - geometries=geojson returns coordinates in [lon, lat] format.
    """
    key = (
        f"route:{round(start_lat, 4)},{round(start_lon, 4)}->"
        f"{round(end_lat, 4)},{round(end_lon, 4)}"
    )

    cached = cache.get(key)
    if cached is not None:
        return Route(
            np.array(cached["coords"]),
            cached["distance_miles"],
            cached["duration_seconds"],
        )

    coord_str = f"{start_lon},{start_lat};{end_lon},{end_lat}"
    data = _request_osrm(coord_str)

    if data.get("code") != "Ok" or not data.get("routes"):
        raise RoutingError(
            f"No route could be generated (OSRM code: {data.get('code')})."
        )

    r = data["routes"][0]

    raw = r["geometry"]["coordinates"]  # [lon, lat]
    coords = np.array(
        [[lat, lon] for lon, lat in raw],
        dtype=float,
    )

    route = Route(
        coords=coords,
        distance_miles=r["distance"] / METERS_PER_MILE,
        duration_seconds=r.get("duration", 0.0),
    )

    cache.set(
        key,
        {
            "coords": route.coords.tolist(),
            "distance_miles": route.distance_miles,
            "duration_seconds": route.duration_seconds,
        },
    )

    return route
