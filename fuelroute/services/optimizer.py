"""
Fuel-stop optimizer.

Problem: Given a route with specified stations (each with distance_along and price per gallon),
vehicle range of 500 miles, and mileage of 10 mpg, determine a fueling plan that
minimizes total fuel cost.

Model (also documented in README):
  * All fuel is purchased along the route -> total gallons = distance / 10.
  * The initial fill occurs at the start of the trip, using the cheapest station
    within 500 miles of the origin (best price you could start with).
  * Subsequent refuels occur only at real stations.

Algorithm: classic optimal look-ahead greedy approach —
  - At the current station, if there is a cheaper station within 500 miles ahead,
    purchase just enough fuel to reach it (do not buy expensive fuel unnecessarily).
  - If no cheaper station is within range, fill the tank fully and go to the
    cheapest station within range.
  - Upon entering the destination range, purchase only enough fuel to reach the destination.
This greedy strategy is provably minimum-cost for capacity-constrained fuel stops.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class FuelStop:
    name: str
    address: str
    city: str
    state: str
    latitude: float
    longitude: float
    price_per_gallon: float
    distance_along_miles: float
    gallons_purchased: float
    cost_usd: float
    detour_miles: float = 0.0
    is_initial_fill: bool = False

    def as_dict(self) -> dict:
        return {
            "name": self.name,
            "address": self.address,
            "city": self.city,
            "state": self.state,
            "latitude": round(self.latitude, 6),
            "longitude": round(self.longitude, 6),
            "price_per_gallon": round(self.price_per_gallon, 3),
            "gallons_purchased": round(self.gallons_purchased, 2),
            "cost_usd": round(self.cost_usd, 2),
            "distance_along_miles": round(self.distance_along_miles, 1),
            "detour_miles": self.detour_miles,
            "is_initial_fill": self.is_initial_fill,
        }


@dataclass
class FuelPlan:
    stops: list[FuelStop] = field(default_factory=list)
    total_distance_miles: float = 0.0
    total_gallons: float = 0.0
    total_cost_usd: float = 0.0
    feasible: bool = True
    message: str = ""

    def as_dict(self) -> dict:
        return {
            "feasible": self.feasible,
            "message": self.message,
            "total_distance_miles": round(self.total_distance_miles, 1),
            "total_gallons": round(self.total_gallons, 2),
            "total_cost_usd": round(self.total_cost_usd, 2),
            "num_fuel_stops": sum(1 for s in self.stops if not s.is_initial_fill),
            "stops": [s.as_dict() for s in self.stops],
        }


class InfeasibleRouteError(Exception):
    def __init__(self, message: str, largest_gap: float | None = None):
        super().__init__(message)
        self.largest_gap = largest_gap


def optimize(
    candidates: list[dict],
    total_distance: float,
    *,
    range_miles: float,
    mpg: float,
) -> FuelPlan:
    """
    candidates: list of dicts with keys: distance_along, price, name, address, city,
                state, latitude, longitude, detour_miles. Order does not matter —
                they will be sorted along the route here.
    Returns a FuelPlan. Raises InfeasibleRouteError if the journey cannot be completed
    within the given range (e.g., 500 miles) between stations.
    """
    plan = FuelPlan(total_distance_miles=total_distance)

    # Short trip: starting tank is sufficient; only one fill needed.
    if total_distance <= 0:
        plan.message = "Start and finish are the same or distance is zero."
        return plan

    stns = sorted(
        (c for c in candidates if 0 < c["distance_along"] < total_distance),
        key=lambda c: c["distance_along"],
    )

    # --- Feasibility: consecutive gaps (0 -> first -> ... -> last -> D) <= range ---
    positions = [0.0] + [s["distance_along"] for s in stns] + [total_distance]
    gaps = [positions[i + 1] - positions[i] for i in range(len(positions) - 1)]
    largest_gap = max(gaps) if gaps else total_distance
    if largest_gap > range_miles:
        raise InfeasibleRouteError(
            f"Journey cannot be completed within {range_miles:.0f}-mile range — "
            f"largest gap between stations is ~{largest_gap:.0f} miles.",
            largest_gap=largest_gap,
        )

    # --- Initial fill price: cheapest station within range of origin ---
    reach_from_origin = [s for s in stns if s["distance_along"] <= range_miles]
    if reach_from_origin:
        origin_src = min(reach_from_origin, key=lambda s: s["price"])
    elif stns:
        origin_src = min(stns, key=lambda s: s["price"])
    else:
        plan.message = "No fuel stations available along the route."
        return plan

    origin_price = origin_src["price"]

    # Synthetic origin stop (distance 0) + real stations
    nodes: list[dict] = [
        {
            "distance_along": 0.0,
            "price": origin_price,
            "name": "Initial fill (trip start)",
            "address": "",
            "city": origin_src["city"],
            "state": origin_src["state"],
            "latitude": origin_src["latitude"],
            "longitude": origin_src["longitude"],
            "detour_miles": 0.0,
            "_initial": True,
        }
    ] + stns

    n = len(nodes)
    purchases: dict[int, float] = {}  # node index -> gallons
    i = 0
    tank_miles = 0.0  # current fuel measured in miles of range (start empty)

    while True:
        cur = nodes[i]
        cur_pos = cur["distance_along"]
        remaining = total_distance - cur_pos

        # Within destination range -> buy only enough to reach destination
        if remaining <= range_miles:
            need = max(0.0, remaining - tank_miles)
            purchases[i] = purchases.get(i, 0.0) + need / mpg
            break

        # Window: stations within range
        window = [
            k
            for k in range(i + 1, n)
            if nodes[k]["distance_along"] - cur_pos <= range_miles
        ]
        if not window:
            raise InfeasibleRouteError(
                "No station within range — journey cannot be completed."
            )

        cheaper = next((k for k in window if nodes[k]["price"] < cur["price"]), None)
        if cheaper is not None:
            dist_to = nodes[cheaper]["distance_along"] - cur_pos
            need = max(0.0, dist_to - tank_miles)
            purchases[i] = purchases.get(i, 0.0) + need / mpg
            tank_miles = max(tank_miles, dist_to) - dist_to
            i = cheaper
        else:
            # No cheaper station: fill tank fully, go to cheapest in range
            need = range_miles - tank_miles
            purchases[i] = purchases.get(i, 0.0) + need / mpg
            tank_miles = range_miles
            target = min(window, key=lambda k: nodes[k]["price"])
            tank_miles -= nodes[target]["distance_along"] - cur_pos
            i = target

    # --- Build plan from purchases ---
    for idx, gallons in sorted(purchases.items()):
        if gallons <= 1e-9:
            continue
        node = nodes[idx]
        cost = gallons * node["price"]
        plan.stops.append(
            FuelStop(
                name=node["name"],
                address=node.get("address", ""),
                city=node["city"],
                state=node["state"],
                latitude=node["latitude"],
                longitude=node["longitude"],
                price_per_gallon=node["price"],
                distance_along_miles=node["distance_along"],
                gallons_purchased=gallons,
                cost_usd=cost,
                detour_miles=node.get("detour_miles", 0.0),
                is_initial_fill=node.get("_initial", False),
            )
        )
        plan.total_gallons += gallons
        plan.total_cost_usd += cost

    plan.stops.sort(key=lambda s: s.distance_along_miles)
    n_stops = sum(1 for s in plan.stops if not s.is_initial_fill)
    plan.message = f"Optimal plan: {n_stops} en-route fuel stop(s)."
    return plan
