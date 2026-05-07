"""
OSRM routing service — fetches driving route geometry.
Uses the free public OSRM demo server (router.project-osrm.org).
"""
import requests
import logging

logger = logging.getLogger(__name__)

OSRM_BASE = "http://router.project-osrm.org/route/v1/driving"


def get_route(start_lat: float, start_lon: float, end_lat: float, end_lon: float) -> dict:
    """
    Fetch the driving route from OSRM.

    Returns a dict with:
        - geometry: GeoJSON LineString (list of [lon, lat] coords)
        - distance_m: total distance in metres
        - duration_s: total duration in seconds
    """
    url = f"{OSRM_BASE}/{start_lon},{start_lat};{end_lon},{end_lat}"
    params = {
        "overview": "full",
        "geometries": "geojson",
        "steps": "false",
    }

    try:
        resp = requests.get(url, params=params, timeout=30)
        resp.raise_for_status()
        data = resp.json()
    except requests.RequestException as e:
        logger.error("OSRM error: %s", e)
        raise ValueError(f"Routing service unavailable: {e}")

    if data.get("code") != "Ok" or not data.get("routes"):
        raise ValueError("OSRM returned no valid route. Check that your locations are within the USA.")

    route = data["routes"][0]
    geometry = route["geometry"]  # GeoJSON LineString {"type": "LineString", "coordinates": [[lon,lat], ...]}
    distance_m = route["distance"]
    duration_s = route["duration"]

    logger.info("OSRM route: %.1f km, %.0f min", distance_m / 1000, duration_s / 60)
    return {
        "geometry": geometry,
        "distance_m": distance_m,
        "duration_s": duration_s,
    }
