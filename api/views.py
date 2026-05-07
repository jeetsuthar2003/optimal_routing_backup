"""
API views for the Fuel Route Optimizer.
"""
import logging
from django.core.cache import cache
from django.shortcuts import render
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status

from api.services.geocoder import geocode
from api.services.router import get_route
from api.services.corridor import get_corridor_stations
from api.services.optimizer import optimize

logger = logging.getLogger(__name__)

CACHE_TIMEOUT = 60 * 60 * 24  # 24 hours


def map_view(request):
    """Serve the Leaflet.js map frontend."""
    return render(request, "api/map.html")


class RouteGeometryView(APIView):
    """
    POST /api/route/geometry/
    Quickly returns just the OSRM route line.
    """
    def post(self, request):
        start = request.data.get("start", "").strip()
        finish = request.data.get("finish", "").strip()
        if not start or not finish:
            return Response({"error": "Start and finish required"}, status=400)
            
        cache_key = f"geom:{start.lower()}:{finish.lower()}"
        cached = cache.get(cache_key)
        if cached:
            return Response(cached)
            
        try:
            start_lat, start_lon = geocode(start)
            end_lat, end_lon = geocode(finish)
            route_data = get_route(start_lat, start_lon, end_lat, end_lon)
            
            payload = {
                "route_geometry": route_data["geometry"],
                "total_miles": route_data["distance_m"] / 1609.34,
                "start": start,
                "finish": finish,
                "start_coords": [start_lat, start_lon],
                "end_coords": [end_lat, end_lon]
            }
            cache.set(cache_key, payload, CACHE_TIMEOUT)
            return Response(payload)
        except ValueError as e:
            return Response({"error": str(e)}, status=400)
        except Exception as e:
            logger.exception("Error fetching geometry")
            return Response({"error": str(e)}, status=500)


class RouteView(APIView):
    """
    POST /api/route/
    Body: {"start": "New York, NY", "finish": "Los Angeles, CA"}

    Returns route geometry, optimal fuel stops, and total cost.
    """

    def post(self, request):
        start = request.data.get("start", "").strip()
        finish = request.data.get("finish", "").strip()
        max_range = float(request.data.get("max_range", 500.0))
        mpg = float(request.data.get("mpg", 10.0))
        current_fuel = float(request.data.get("current_fuel", 10.0))
        algorithm = request.data.get("algorithm", "greedy").strip()

        if not start or not finish:
            return Response({"error": "Both 'start' and 'finish' fields are required."}, status=400)

        # Cache key based on normalised input, settings, and algorithm choice
        cache_key = f"route:{start.lower()}:{finish.lower()}:{max_range}:{mpg}:{current_fuel}:{algorithm}"
        cached = cache.get(cache_key)
        if cached:
            logger.info("Cache hit for route: %s → %s [%s]", start, finish, algorithm)
            return Response(cached)

        try:
            # We can optimise RouteView by fetching geom cache if available
            geom_key = f"geom:{start.lower()}:{finish.lower()}"
            geom_cached = cache.get(geom_key)
            if geom_cached:
                geometry = geom_cached["route_geometry"]
                total_miles = geom_cached["total_miles"]
            else:
                # Step 1: Geocode
                start_lat, start_lon = geocode(start)
                end_lat, end_lon = geocode(finish)

                # Step 2: Get route from OSRM (single API call)
                route_data = get_route(start_lat, start_lon, end_lat, end_lon)
                geometry = route_data["geometry"]
                total_miles = route_data["distance_m"] / 1609.34

            # Step 3: Corridor search (single DB query via PostGIS)
            stations = get_corridor_stations(geometry)

            # Step 4: Run selected optimization algorithm
            result = optimize(
                stations, geometry, total_miles,
                max_range, mpg, current_fuel,
                algorithm=algorithm,
            )

            payload = {
                "route_geometry": geometry,
                "fuel_stops": result["fuel_stops"],
                "total_miles": result["total_miles"],
                "total_cost": result["total_cost"],
                "algorithm": result["algorithm"],
                "start": start,
                "finish": finish,
            }

            # Cache the result
            cache.set(cache_key, payload, CACHE_TIMEOUT)

            return Response(payload)

        except ValueError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            logger.exception("Unexpected error processing route")
            return Response(
                {"error": f"Internal error: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
