"""
Geospatial helpers — fully vectorized with NumPy (no need for SciPy).

This module makes route-matching fast: bounding-box prefilter + vectorized Haversine
distances, so that no map API calls are needed for station matching.
"""

from __future__ import annotations

import numpy as np

EARTH_RADIUS_MILES = 3958.7613


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute the great-circle distance in miles between two points."""
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dphi = np.radians(lat2 - lat1)
    dlmb = np.radians(lon2 - lon1)
    a = np.sin(dphi / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dlmb / 2) ** 2
    return float(2 * EARTH_RADIUS_MILES * np.arcsin(np.sqrt(a)))


def haversine_matrix(
    lats_a: np.ndarray, lons_a: np.ndarray, lats_b: np.ndarray, lons_b: np.ndarray
) -> np.ndarray:
    """
    Compute the pairwise distance matrix (miles) between point set A (rows) and B (columns).
    Fully vectorized. Output shape: (len(A), len(B)).
    """
    la = np.radians(lats_a)[:, None]
    lb = np.radians(lats_b)[None, :]
    dphi = lb - la
    dlmb = np.radians(lons_b)[None, :] - np.radians(lons_a)[:, None]
    a = np.sin(dphi / 2) ** 2 + np.cos(la) * np.cos(lb) * np.sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * np.arcsin(np.sqrt(a))


def cumulative_distances(coords: np.ndarray) -> np.ndarray:
    """
    Compute cumulative distances along a polyline.

    coords: (N, 2) array of [lat, lon]. Returns an array of length N giving
    cumulative miles from the start of the polyline (coords[0] -> 0 miles).
    """
    if len(coords) < 2:
        return np.zeros(len(coords))
    lat1, lon1 = coords[:-1, 0], coords[:-1, 1]
    lat2, lon2 = coords[1:, 0], coords[1:, 1]
    la1, la2 = np.radians(lat1), np.radians(lat2)
    dphi = np.radians(lat2 - lat1)
    dlmb = np.radians(lon2 - lon1)
    a = np.sin(dphi / 2) ** 2 + np.cos(la1) * np.cos(la2) * np.sin(dlmb / 2) ** 2
    seg = 2 * EARTH_RADIUS_MILES * np.arcsin(np.sqrt(a))
    return np.concatenate([[0.0], np.cumsum(seg)])


def downsample_polyline(coords: np.ndarray, max_points: int) -> np.ndarray:
    """
    Evenly downsample a polyline to at most `max_points` while preserving endpoints.
    """
    n = len(coords)
    if n <= max_points:
        return coords
    idx = np.linspace(0, n - 1, max_points).round().astype(int)
    idx = np.unique(idx)
    return coords[idx]
