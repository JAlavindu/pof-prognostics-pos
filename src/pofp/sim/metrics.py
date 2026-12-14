"""Measures for the service year (PROJECT_PLAN.md 10: decisions and planning metrics)."""
from __future__ import annotations

import numpy as np

EARTH_KM = 6371.0
ROAD_FACTOR = 1.4     # road km per straight-line km, until a road network is added


def haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in km (arrays broadcast)."""
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dlat, dlon = p2 - p1, np.radians(lon2) - np.radians(lon1)
    a = np.sin(dlat / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dlon / 2) ** 2
    return 2 * EARTH_KM * np.arcsin(np.sqrt(a))


def tour_km(lat, lon, depot) -> float:
    """Road km of a nearest-neighbour tour from the depot through every point and back.

    A simple stand-in for the week's routes until planner/routes.py exists; the planner is
    compared on its own distances, this only gives baseline policies a travel figure.
    """
    lat, lon = np.asarray(lat, float), np.asarray(lon, float)
    if len(lat) == 0:
        return 0.0
    left = np.ones(len(lat), bool)
    here = depot
    total = 0.0
    for _ in range(len(lat)):
        d = np.where(left, haversine_km(here[0], here[1], lat, lon), np.inf)
        j = int(np.argmin(d))
        total += d[j]
        left[j] = False
        here = (lat[j], lon[j])
    total += haversine_km(here[0], here[1], depot[0], depot[1])
    return float(total * ROAD_FACTOR)


def cvar(values, alpha: float = 0.95) -> float:
    """Conditional value at risk: the mean of the worst (1 - alpha) share of values
    (e.g. unplanned failures across seeds; H3)."""
    v = np.sort(np.asarray(values, float))
    k = max(1, int(np.ceil(round((1 - alpha) * len(v), 9))))   # round: 0.05 * 100 = 5.000000000000004
    return float(v[-k:].mean())
