"""
Geocoding service using OpenStreetMap Nominatim (free, no API key).
"""
import requests
import logging

logger = logging.getLogger(__name__)

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
HEADERS = {"User-Agent": "SpotterFuelRouteOptimizer/1.0"}


def geocode(location: str) -> tuple[float, float]:
    """
    Convert a location string (e.g. 'New York, NY') to (latitude, longitude).
    Raises ValueError if the location cannot be found.
    """
    params = {
        "q": location,
        "format": "json",
        "limit": 1,
        "countrycodes": "us",
    }
    try:
        resp = requests.get(NOMINATIM_URL, params=params, headers=HEADERS, timeout=10)
        resp.raise_for_status()
        results = resp.json()
    except requests.RequestException as e:
        logger.error("Nominatim geocoding error: %s", e)
        raise ValueError(f"Geocoding service unavailable: {e}")

    if not results:
        raise ValueError(f"Location not found: '{location}'. Try a more specific name like 'New York, NY'.")

    lat = float(results[0]["lat"])
    lon = float(results[0]["lon"])
    logger.info("Geocoded '%s' → (%.5f, %.5f)", location, lat, lon)
    return lat, lon
