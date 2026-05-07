"""
Corridor search — finds fuel stations within a geographic corridor along the route.
Uses raw PostGIS SQL (ST_DWithin with geography type) for high performance.
Falls back to Haversine-based Python filtering if PostGIS is unavailable.
"""
import json
import logging
import math

from django.db import connection, DatabaseError

logger = logging.getLogger(__name__)

CORRIDOR_MILES = 2.0
CORRIDOR_METERS = CORRIDOR_MILES * 1609.34  # ~3218 m


def _haversine_dist(lat1, lon1, lat2, lon2) -> float:
    """Distance in miles between two lat/lon points."""
    R = 3958.8  # Earth radius in miles
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _point_to_segment_dist_miles(px, py, ax, ay, bx, by) -> float:
    """Approximate distance from point (px,py) to segment (ax,ay)-(bx,by) in miles."""
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return _haversine_dist(py, px, ay, ax)
    t = max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    closest_x = ax + t * dx
    closest_y = ay + t * dy
    return _haversine_dist(py, px, closest_y, closest_x)


def _fallback_filter(coords, stations_qs) -> list:
    """Python-based corridor filter when PostGIS unavailable."""
    results = []
    for st in stations_qs:
        min_d = min(
            _point_to_segment_dist_miles(st.longitude, st.latitude, coords[i][0], coords[i][1],
                                         coords[i + 1][0], coords[i + 1][1])
            for i in range(len(coords) - 1)
        )
        if min_d <= CORRIDOR_MILES:
            results.append({
                "opis_id": st.opis_id,
                "name": st.name,
                "address": st.address,
                "city": st.city,
                "state": st.state,
                "price": float(st.price),
                "latitude": st.latitude,
                "longitude": st.longitude,
            })
    return sorted(results, key=lambda s: s["price"])


def get_corridor_stations(route_geojson: dict) -> list:
    """
    Return all fuel stations within CORRIDOR_MILES of the route, sorted by price asc.

    Args:
        route_geojson: GeoJSON LineString dict from OSRM
    Returns:
        List of station dicts ordered by price asc
    """
    coords = route_geojson["coordinates"]  # [[lon, lat], ...]
    geojson_str = json.dumps(route_geojson)

    # Try PostGIS first
    try:
        sql = """
            SELECT
                opis_id, name, address, city, state,
                price, latitude, longitude
            FROM mock_spotter_table
            WHERE ST_DWithin(
                ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)::geography,
                ST_GeomFromGeoJSON(%s)::geography,
                %s
            )
            ORDER BY price ASC
        """
        with connection.cursor() as cur:
            cur.execute(sql, [geojson_str, CORRIDOR_METERS])
            rows = cur.fetchall()
            columns = ["opis_id", "name", "address", "city", "state", "price", "latitude", "longitude"]
            stations = [dict(zip(columns, row)) for row in rows]
            # Ensure price is float
            for s in stations:
                s["price"] = float(s["price"])
            logger.info("PostGIS corridor found %d stations", len(stations))
            return stations

    except DatabaseError as e:
        logger.warning("PostGIS query failed (%s), falling back to Python filter", e)
        from api.models import FuelStation
        return _fallback_filter(coords, FuelStation.objects.all())
