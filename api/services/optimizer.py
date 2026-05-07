"""
Greedy fuel stop optimizer.

Algorithm:
1. Project each station onto the route as a "distance from start" value (miles).
2. Starting at 0 miles (full tank = 500 miles range), find the cheapest station
   reachable within the next 500 miles.
3. Fill up completely there, advance, repeat until destination is within range.
4. Calculate gallons and cost at each stop.

Vehicle specs: 500-mile max range, 10 MPG → 50-gallon max tank.
"""
import math
import logging
from typing import List, Dict, Any

logger = logging.getLogger(__name__)

MAX_RANGE_MILES = 500.0
MPG = 10.0
TANK_GALLONS = MAX_RANGE_MILES / MPG  # 50 gallons


def _haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distance in miles between two lat/lon points."""
    R = 3958.8
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _cumulative_distances(coords: list) -> list:
    """
    Given route coords [[lon, lat], ...], return cumulative mile distances
    from the start for each coordinate point.
    """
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
    """
    Find the distance-from-start (miles) where the station is closest to the route.
    Returns the cumulative distance at the closest projection point.
    """
    best_dist_from_start = 0.0
    best_perp = float("inf")

    for i in range(len(coords) - 1):
        lon1, lat1 = coords[i]
        lon2, lat2 = coords[i + 1]

        # Vector projection (works reasonably well for short segments in lat/lon space)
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
            # Interpolate cumulative distance
            best_dist_from_start = cum_dists[i] + t * _haversine(lat1, lon1, lat2, lon2)

    return best_dist_from_start


def optimize(
    stations: List[Dict[str, Any]],
    route_geojson: dict,
    total_distance_miles: float,
    max_range_miles: float = 500.0,
    mpg: float = 10.0,
    current_fuel: float = 0.0,
) -> Dict[str, Any]:
    """
    Run the greedy optimizer and return selected fuel stops with costs.

    Args:
        stations: List of station dicts (from corridor service), pre-sorted by price asc
        route_geojson: GeoJSON LineString from OSRM
        total_distance_miles: total route length in miles
        max_range_miles: Vehicle max range
        mpg: Miles per gallon
        current_fuel: Fuel currently in tank (gallons)

    Returns:
        {
            "fuel_stops": [{...station fields, gallons, cost, miles_from_start}, ...],
            "total_cost": float,
            "total_miles": float,
        }
    """
    tank_gallons = max_range_miles / mpg
    coords = route_geojson["coordinates"]  # [[lon, lat], ...]
    cum_dists = _cumulative_distances(coords)

    if not stations:
        raise ValueError(
            "No fuel stations found along this route. "
            "This is unusual for US routes — try adjusting the corridor width."
        )

    # Annotate each station with its distance from route start
    for st in stations:
        st["_route_mile"] = _project_station_onto_route(
            st["latitude"], st["longitude"], coords, cum_dists
        )

    # Sort by position along route (ascending)
    stations_by_pos = sorted(stations, key=lambda s: s["_route_mile"])

    # ── Greedy algorithm ────────────────────────────────────────────────────
    fuel_stops = []
    current_mile = 0.0
    total_cost = 0.0

    while True:
        # Range is either how much fuel we had starting out (first iteration) or full tank otherwise
        remaining_range = (current_fuel * mpg) if (current_mile == 0.0) else max_range_miles

        # Can we reach the destination directly?
        if current_mile + remaining_range >= total_distance_miles:
            break

        # Find all stations reachable from current position
        reachable = [
            s for s in stations_by_pos
            if current_mile < s["_route_mile"] <= current_mile + remaining_range
        ]

        if not reachable:
            raise ValueError(
                f"No fuel station found within the next {remaining_range} miles "
                f"from mile {current_mile:.0f}. Vehicle cannot complete the journey."
            )

        # Choose cheapest reachable station
        best = min(reachable, key=lambda s: s["price"])

        miles_driven_to_station = best["_route_mile"] - current_mile
        
        gallons_used = miles_driven_to_station / mpg
        if current_mile == 0.0:
            gallons_in_tank_at_station = current_fuel - gallons_used
        else:
            gallons_in_tank_at_station = tank_gallons - gallons_used

        gallons_to_fill = tank_gallons - gallons_in_tank_at_station  # top up to full
        cost = gallons_to_fill * best["price"]
        total_cost += cost

        fuel_stops.append({
            "opis_id": best["opis_id"],
            "name": best["name"],
            "address": best["address"],
            "city": best["city"],
            "state": best["state"],
            "price": best["price"],
            "latitude": best["latitude"],
            "longitude": best["longitude"],
            "miles_from_start": round(best["_route_mile"], 1),
            "gallons": round(gallons_to_fill, 2),
            "cost": round(cost, 2),
        })

        logger.info(
            "Stop at %s (%s) — mile %.1f, $%.3f/gal, %.2f gal, $%.2f",
            best["name"], best["state"], best["_route_mile"],
            best["price"], gallons_to_fill, cost,
        )

        current_mile = best["_route_mile"]

    # Final leg: fuel needed to reach destination
    final_miles = total_distance_miles - current_mile
    final_gallons_needed = final_miles / mpg
    
    # Check if we have enough fuel in tank already (e.g. initial fuel was large)
    # If not, we pay for what we need up to final cost, using last known price
    if fuel_stops:
        last_price = fuel_stops[-1]["price"]
        final_cost = final_gallons_needed * last_price
    else:
        # No stops needed — was initial fuel enough?
        if (current_fuel * mpg) >= total_distance_miles:
            final_cost = 0.0  # Already had enough fuel
        else:
            # We magically jumped to the end without stops? Should have raised ValueError if unreachable.
            last_price = min(s["price"] for s in stations) if stations else 3.50
            final_cost = final_gallons_needed * last_price

    total_cost += final_cost if fuel_stops else 0.0

    logger.info(
        "Optimized: %d stops, total cost $%.2f for %.1f miles",
        len(fuel_stops), total_cost, total_distance_miles,
    )

    return {
        "fuel_stops": fuel_stops,
        "total_cost": round(total_cost, 2),
        "total_miles": round(total_distance_miles, 1),
    }
