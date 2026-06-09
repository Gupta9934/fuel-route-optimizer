"""
Tests — `python manage.py test`.
"""

from __future__ import annotations

import numpy as np
from django.test import TestCase

from fuelroute.services.geo import cumulative_distances, haversine_miles
from fuelroute.services.optimizer import InfeasibleRouteError, optimize


def _stn(dist, price, name="S"):
    return {
        "distance_along": dist,
        "price": price,
        "name": name,
        "address": "",
        "city": "Town",
        "state": "TX",
        "latitude": 0.0,
        "longitude": 0.0,
        "detour_miles": 0.0,
    }


class OptimizerTests(TestCase):
    KW = {"range_miles": 500.0, "mpg": 10.0}

    def test_short_trip_single_fill(self):
        # 300 mi trip, ek sasta station range me.
        plan = optimize([_stn(50, 3.00)], 300, **self.KW)
        self.assertTrue(plan.feasible)
        # 300 mi / 10 mpg = 30 gal @ 3.00 = 90.0
        self.assertAlmostEqual(plan.total_gallons, 30.0, places=2)
        self.assertAlmostEqual(plan.total_cost_usd, 90.0, places=2)

    def test_prefers_cheaper_downstream(self):
        # Origin ke paas mehnga (4.0), aage saste (2.0) — greedy ko saste se bharna chahiye.
        stns = [_stn(10, 4.00, "expensive"), _stn(400, 2.00, "cheap")]
        plan = optimize(stns, 800, **self.KW)
        self.assertTrue(plan.feasible)
        # Total 80 gal. Optimal: thoda 4.0 wala (pehle 400 mi tak pahunchne ke liye)
        # phir baaki 2.0 wala. Naive "sab 4.0" = 320 se kam hona chahiye.
        self.assertLess(plan.total_cost_usd, 320.0)
        self.assertAlmostEqual(plan.total_gallons, 80.0, places=2)

    def test_infeasible_large_gap(self):
        # 1200 mi, beech me sirf ek station -> 600 mi gap > 500 range.
        with self.assertRaises(InfeasibleRouteError):
            optimize([_stn(600, 3.0)], 1200, **self.KW)

    def test_multiple_stops_needed(self):
        # 1400 mi, har 300 mi par station.
        stns = [_stn(d, 3.0) for d in (300, 600, 900, 1200)]
        plan = optimize(stns, 1400, **self.KW)
        self.assertTrue(plan.feasible)
        self.assertAlmostEqual(plan.total_gallons, 140.0, places=2)
        en_route = [s for s in plan.stops if not s.is_initial_fill]
        self.assertGreaterEqual(len(en_route), 1)

    def test_total_gallons_equals_distance_over_mpg(self):
        stns = [_stn(d, 2.5 + (d % 3) * 0.4) for d in range(100, 2000, 120)]
        plan = optimize(stns, 2000, **self.KW)
        self.assertAlmostEqual(plan.total_gallons, 200.0, places=1)


class GeoTests(TestCase):
    def test_haversine_known_distance(self):
        # NYC -> LA approx 2445 mi (great circle).
        d = haversine_miles(40.7128, -74.0060, 34.0522, -118.2437)
        self.assertTrue(2400 < d < 2480, d)

    def test_cumulative_monotonic(self):
        coords = np.array([[40.0, -74.0], [40.0, -75.0], [40.0, -76.0]])
        cum = cumulative_distances(coords)
        self.assertEqual(cum[0], 0.0)
        self.assertTrue(cum[1] < cum[2])
