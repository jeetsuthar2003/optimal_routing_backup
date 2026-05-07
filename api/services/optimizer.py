"""
Fuel stop optimizers — three algorithms available via optimize(algorithm=...).

  "greedy"                — Classic greedy: at each position pick the cheapest
                            station reachable within the full tank range.

  "min_fuel_limit_greedy" — Same as greedy but only triggers a stop when
                            remaining fuel drops to ≤ 25% of tank capacity,
                            reducing short/frequent stops.

  "dynamic_programming"   — Globally optimal O(N²) DP.  Models stations +
                            start + destination as N+2 nodes sorted by route
                            mile.  dp[i] = min cost to arrive at node i.
                            Transitions fill to full at each intermediate stop
                            and track arrive_fuel per node.  Parent pointers
                            reconstruct the cheapest path.

Default vehicle: 500-mile max range, 10 MPG → 50-gallon max tank.
"""

import math
import logging
from typing import List, Dict, Any

logger = logging.getLogger(__name__)

MAX_RANGE_MILES = 500.0
MPG = 10.0
TANK_GALLONS = MAX_RANGE_MILES / MPG  # 50 gallons


# ── Geometry helpers ──────────────────────────────────────────────────────────

def _haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distance in miles between two lat/lon points."""
    R = 3958.8
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _cumulative_distances(coords: list) -> list:
    """Given [[lon, lat], ...] return cumulative mile distances from start."""
    cum = [0.0]
    for i in range(1, len(coords)):
        lon1, lat1 = coords[i - 1]
        lon2, lat2 = coords[i]
        cum.append(cum[-1] + _haversine(lat1, lon1, lat2, lon2))
    return cum


def _project_station_onto_route(
    station_lat: float,
    station_lon: float,
    coords: list,
    cum_dists: list,
) -> float:
    """Return cumulative distance (miles from start) of closest route point."""
    best_dist = 0.0
    best_perp = float("inf")

    for i in range(len(coords) - 1):
        lon1, lat1 = coords[i]
        lon2, lat2 = coords[i + 1]
        dx = lon2 - lon1
        dy = lat2 - lat1
        seg_len_sq = dx * dx + dy * dy
        if seg_len_sq == 0:
            t = 0.0
        else:
            t = max(0.0, min(1.0, (
                (station_lon - lon1) * dx + (station_lat - lat1) * dy
            ) / seg_len_sq))
        proj_lon = lon1 + t * dx
        proj_lat = lat1 + t * dy
        perp_d = _haversine(station_lat, station_lon, proj_lat, proj_lon)
        if perp_d < best_perp:
            best_perp = perp_d
            best_dist = cum_dists[i] + t * _haversine(lat1, lon1, lat2, lon2)
    return best_dist


def _annotate_and_sort(
    stations: List[Dict[str, Any]],
    coords: list,
    cum_dists: list,
) -> List[Dict[str, Any]]:
    """Tag each station with _route_mile and return sorted by route position."""
    for st in stations:
        st["_route_mile"] = _project_station_onto_route(
            st["latitude"], st["longitude"], coords, cum_dists
        )
    return sorted(stations, key=lambda s: s["_route_mile"])


def _make_stop_record(
    station: Dict[str, Any],
    fuel_on_arrival: float,
    tank_gallons: float,
) -> tuple:
    """Return (stop_dict, gallons_filled, cost)."""
    gallons = tank_gallons - fuel_on_arrival
    cost = gallons * station["price"]
    record = {
        "opis_id": station["opis_id"],
        "name": station["name"],
        "address": station["address"],
        "city": station["city"],
        "state": station["state"],
        "price": station["price"],
        "latitude": station["latitude"],
        "longitude": station["longitude"],
        "miles_from_start": round(station["_route_mile"], 1),
        "gallons": round(gallons, 2),
        "cost": round(cost, 2),
    }
    return record, gallons, cost


# ── Algorithm 1: Classic Greedy ───────────────────────────────────────────────

def _greedy(
    stations: List[Dict[str, Any]],
    total_miles: float,
    max_range: float,
    mpg: float,
    tank: float,
    start_fuel: float,
) -> Dict[str, Any]:
    """Always pick the cheapest station reachable within the current range."""
    stops = []
    pos = 0.0
    total_cost = 0.0

    while True:
        rng = (start_fuel * mpg) if pos == 0.0 else max_range
        if pos + rng >= total_miles:
            break

        reachable = [s for s in stations if pos < s["_route_mile"] <= pos + rng]
        if not reachable:
            raise ValueError(
                f"No fuel station within {rng:.0f} mi of mile {pos:.0f}. "
                "Vehicle cannot complete the journey."
            )
        best = min(reachable, key=lambda s: s["price"])

        driven = best["_route_mile"] - pos
        fuel_arrive = (start_fuel - driven / mpg) if pos == 0.0 else (tank - driven / mpg)
        rec, _, cost = _make_stop_record(best, fuel_arrive, tank)
        total_cost += cost
        stops.append(rec)
        logger.info("[greedy] %s, mile %.1f, $%.3f, %.2f gal", best["name"], best["_route_mile"], best["price"], rec["gallons"])
        pos = best["_route_mile"]

    return {"fuel_stops": stops, "total_cost": round(total_cost, 2)}


# ── Algorithm 2: Min-Fuel-Limit Greedy ───────────────────────────────────────

def _min_fuel_limit_greedy(
    stations: List[Dict[str, Any]],
    total_miles: float,
    max_range: float,
    mpg: float,
    tank: float,
    start_fuel: float,
    threshold_pct: float = 0.25,
) -> Dict[str, Any]:
    """
    Only looks for a stop when fuel ≤ threshold_pct of tank (default 25%).
    Falls back to emergency greedy if that would leave no reachable stations.
    """
    stops = []
    pos = 0.0
    fuel = start_fuel
    total_cost = 0.0
    threshold = tank * threshold_pct

    while True:
        current_range = fuel * mpg
        if pos + current_range >= total_miles:
            break

        miles_to_threshold = max(0.0, (fuel - threshold) * mpg)
        reachable_all = [s for s in stations if pos < s["_route_mile"] <= pos + current_range]
        if not reachable_all:
            raise ValueError(
                f"No fuel station within {current_range:.0f} mi of mile {pos:.0f}. "
                "Vehicle cannot complete the journey."
            )

        if fuel > threshold:
            # Prefer stops after the threshold point (skip short stops)
            after_threshold = [s for s in reachable_all if s["_route_mile"] >= pos + miles_to_threshold]
            best = min(after_threshold or reachable_all, key=lambda s: s["price"])
        else:
            best = min(reachable_all, key=lambda s: s["price"])

        driven = best["_route_mile"] - pos
        fuel_arrive = fuel - driven / mpg
        rec, _, cost = _make_stop_record(best, fuel_arrive, tank)
        total_cost += cost
        stops.append(rec)
        logger.info("[mfl_greedy] %s, mile %.1f, $%.3f, %.2f gal", best["name"], best["_route_mile"], best["price"], rec["gallons"])
        pos = best["_route_mile"]
        fuel = tank  # topped up

    return {"fuel_stops": stops, "total_cost": round(total_cost, 2)}


# ── Algorithm 3: Dynamic Programming ─────────────────────────────────────────

def _dp(
    stations: List[Dict[str, Any]],
    total_miles: float,
    max_range: float,
    mpg: float,
    tank: float,
    start_fuel: float,
) -> Dict[str, Any]:
    """
    Globally optimal DP.

    Nodes  0 = start, 1..N = stations (sorted by route mile), N+1 = destination.
    dp[i]          = minimum cumulative fuel cost to arrive at node i.
    arrive_fuel[i] = gallons in tank on arrival at node i (before refuelling).
    parent[i]      = previous node index for path reconstruction.

    Transition (i → j):
      depart_fuel_i = start_fuel   if i == 0 (no purchase at start)
                    = tank          otherwise (topped to full at i)
      cost_at_i    = price[i] × (tank − arrive_fuel[i])   (i > 0)
                   = 0                                      (i == 0)
      candidate     = dp[i] + cost_at_i    (cost of buying at i to then go to j)
      if candidate < dp[j]:  update dp[j], arrive_fuel[j], parent[j]
    """
    N = len(stations)
    # node 0 = start, 1..N = stations, N+1 = destination
    miles  = [0.0]  + [s["_route_mile"] for s in stations] + [total_miles]
    prices = [0.0]  + [s["price"]       for s in stations] + [0.0]

    INF         = float("inf")
    dp          = [INF] * (N + 2)
    arrive_fuel = [0.0] * (N + 2)
    parent      = [-1]  * (N + 2)

    dp[0]          = 0.0
    arrive_fuel[0] = start_fuel

    for i in range(N + 1):           # source: start + all stations
        if dp[i] == INF:
            continue

        depart = start_fuel if i == 0 else tank
        rng    = depart * mpg

        for j in range(i + 1, N + 2):
            dist = miles[j] - miles[i]
            if dist > rng + 1e-9:
                break                 # stations are sorted → no further j reachable

            fuel_arrive_j = depart - dist / mpg

            # Cost incurred AT node i (buying to fill to full before leaving)
            if i == 0:
                cost_i = 0.0         # no purchase at start
            else:
                cost_i = prices[i] * (tank - arrive_fuel[i])

            candidate = dp[i] + cost_i
            if candidate < dp[j]:
                dp[j]          = candidate
                arrive_fuel[j] = fuel_arrive_j
                parent[j]      = i

    dest = N + 1
    if dp[dest] == INF:
        raise ValueError(
            "Dynamic programming: no feasible route found. "
            "Check that the vehicle range covers the longest gap between stations."
        )

    # Reconstruct path via parent pointers
    path, node = [], dest
    while node != -1:
        path.append(node)
        node = parent[node]
    path.reverse()

    stops      = []
    total_cost = 0.0
    for node_idx in path:
        if node_idx == 0 or node_idx == dest:
            continue
        st = stations[node_idx - 1]
        af = arrive_fuel[node_idx]
        gallons = tank - af
        cost = st["price"] * gallons
        total_cost += cost
        rec = {
            "opis_id":         st["opis_id"],
            "name":            st["name"],
            "address":         st["address"],
            "city":            st["city"],
            "state":           st["state"],
            "price":           st["price"],
            "latitude":        st["latitude"],
            "longitude":       st["longitude"],
            "miles_from_start": round(st["_route_mile"], 1),
            "gallons":         round(gallons, 2),
            "cost":            round(cost, 2),
        }
        stops.append(rec)
        logger.info("[dp] %s, mile %.1f, $%.3f, %.2f gal", st["name"], st["_route_mile"], st["price"], gallons)

    logger.info("[dp] %d stops, total $%.2f", len(stops), total_cost)
    return {"fuel_stops": stops, "total_cost": round(total_cost, 2)}


# ── Public dispatcher ─────────────────────────────────────────────────────────

def optimize(
    stations: List[Dict[str, Any]],
    route_geojson: dict,
    total_distance_miles: float,
    max_range_miles: float = 500.0,
    mpg: float = 10.0,
    current_fuel: float = 0.0,
    algorithm: str = "greedy",
) -> Dict[str, Any]:
    """
    Run the selected optimizer and return selected fuel stops with costs.

    Args:
        stations:             Station dicts from corridor service.
        route_geojson:        GeoJSON LineString from OSRM.
        total_distance_miles: Total route length in miles.
        max_range_miles:      Vehicle max range (miles).
        mpg:                  Miles per gallon.
        current_fuel:         Fuel currently in tank (gallons).
        algorithm:            One of 'greedy', 'min_fuel_limit_greedy',
                              'dynamic_programming'.

    Returns:
        {fuel_stops, total_cost, total_miles, algorithm}
    """
    valid = {"greedy", "min_fuel_limit_greedy", "dynamic_programming"}
    if algorithm not in valid:
        raise ValueError(f"Unknown algorithm '{algorithm}'. Choose: {sorted(valid)}")

    if not stations:
        raise ValueError(
            "No fuel stations found along this route. "
            "This is unusual for US routes — try adjusting the corridor width."
        )

    coords    = route_geojson["coordinates"]
    cum_dists = _cumulative_distances(coords)
    tank      = max_range_miles / mpg

    sorted_stations = _annotate_and_sort(stations, coords, cum_dists)

    logger.info(
        "Optimizer: %s | %.1f mi | range=%.0f | mpg=%.1f | start_fuel=%.1f gal",
        algorithm, total_distance_miles, max_range_miles, mpg, current_fuel,
    )

    if algorithm == "greedy":
        result = _greedy(sorted_stations, total_distance_miles, max_range_miles, mpg, tank, current_fuel)
    elif algorithm == "min_fuel_limit_greedy":
        result = _min_fuel_limit_greedy(sorted_stations, total_distance_miles, max_range_miles, mpg, tank, current_fuel)
    else:  # dynamic_programming
        result = _dp(sorted_stations, total_distance_miles, max_range_miles, mpg, tank, current_fuel)

    logger.info(
        "Done [%s]: %d stops, $%.2f total",
        algorithm, len(result["fuel_stops"]), result["total_cost"],
    )
    return {
        "fuel_stops":  result["fuel_stops"],
        "total_cost":  result["total_cost"],
        "total_miles": round(total_distance_miles, 1),
        "algorithm":   algorithm,
    }
