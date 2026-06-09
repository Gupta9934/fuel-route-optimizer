""" """

from __future__ import annotations

import logging
import threading

import numpy as np
from django.conf import settings

from .geo import cumulative_distances, downsample_polyline, haversine_matrix

logger = logging.getLogger(__name__)


class StationIndex:
    """Saare fuel stations ka in-memory snapshot (lat/lon/price/meta)."""

    def __init__(self, lats, lons, prices, meta):
        self.lats = np.asarray(lats, dtype=float)
        self.lons = np.asarray(lons, dtype=float)
        self.prices = np.asarray(prices, dtype=float)
        self.meta = meta  # list[dict] same order

    def __len__(self) -> int:
        return len(self.prices)

    def stations_near_route(self, route_coords: np.ndarray) -> list[dict]:
        """
               Return all stations that fall within the route corridor, default 8 miles, along with their distance_along value, which is the distance in miles from the route origin.

        Algorithm:

        Prefilter stations using the route's bounding box with corridor padding.
        Downsample the route polyline and compute cumulative distances.
        Use a vectorized Haversine calculation to measure distances between candidate stations and sampled route points.
        A station is considered on route if its minimum distance to the route is less than or equal to the corridor threshold. The nearest sampled route point is used to determine its distance_along value.
        """
        if len(self) == 0 or len(route_coords) < 2:
            return []

        corridor = settings.ROUTE_CORRIDOR_MILES
        samples = downsample_polyline(route_coords, settings.MAX_ROUTE_SAMPLES)
        cum = cumulative_distances(samples)  # miles along route at each sample

        # --- 1) bounding box prefilter (padding ~ corridor in degrees) ---
        pad = corridor / 69.0 + 0.1  # ~69 mi per degree lat; lon thoda generous
        mn_lat, mx_lat = samples[:, 0].min() - pad, samples[:, 0].max() + pad
        mn_lon, mx_lon = samples[:, 1].min() - pad, samples[:, 1].max() + pad
        mask = (
            (self.lats >= mn_lat)
            & (self.lats <= mx_lat)
            & (self.lons >= mn_lon)
            & (self.lons <= mx_lon)
        )
        idxs = np.nonzero(mask)[0]
        if idxs.size == 0:
            return []

        # --- 2) vectorized distance to every sample point ---
        dmat = haversine_matrix(
            self.lats[idxs], self.lons[idxs], samples[:, 0], samples[:, 1]
        )
        min_d = dmat.min(axis=1)
        nearest_sample = dmat.argmin(axis=1)

        on_route = min_d <= corridor
        results: list[dict] = []
        for local_i, keep in enumerate(on_route):
            if not keep:
                continue
            gi = idxs[local_i]
            results.append(
                {
                    **self.meta[gi],
                    "latitude": float(self.lats[gi]),
                    "longitude": float(self.lons[gi]),
                    "price": float(self.prices[gi]),
                    "distance_along": float(cum[nearest_sample[local_i]]),
                    "detour_miles": round(float(min_d[local_i]), 2),
                }
            )
        results.sort(key=lambda s: s["distance_along"])
        return results


# ---------------------------------------------------------------------------
# Lazy thread-safe singleton
# ---------------------------------------------------------------------------
_index: StationIndex | None = None
_lock = threading.Lock()


def get_station_index(force_reload: bool = False) -> StationIndex:
    global _index
    if _index is not None and not force_reload:
        return _index
    with _lock:
        if _index is None or force_reload:
            _index = _build_from_db()
    return _index


def _build_from_db() -> StationIndex:
    # Import yahan (top-level pe nahi) taaki Django apps ready hone se pehle
    # model import na ho.
    from fuelroute.models import FuelStation

    rows = list(
        FuelStation.objects.values(
            "opis_id",
            "name",
            "address",
            "city",
            "state",
            "retail_price",
            "latitude",
            "longitude",
        )
    )
    lats = [r["latitude"] for r in rows]
    lons = [r["longitude"] for r in rows]
    prices = [r["retail_price"] for r in rows]
    meta = [
        {
            "opis_id": r["opis_id"],
            "name": r["name"],
            "address": r["address"],
            "city": r["city"],
            "state": r["state"],
        }
        for r in rows
    ]
    logger.info("StationIndex built: %d stations in memory", len(rows))
    return StationIndex(lats, lons, prices, meta)
