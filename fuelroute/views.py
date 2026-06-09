"""
API views.

RouteView orchestrates the complete route optimization workflow:

    1. Geocode origin and destination
       (offline database or Nominatim, with caching)

    2. Retrieve the route from OSRM
       (exactly one routing API call, cached)

    3. Find fuel stations along the route corridor
       (performed locally in memory, no external API calls)

    4. Compute the optimal fuel plan
       (greedy optimization algorithm)

    5. Return a JSON response containing:
       route geometry, fuel stops, cost summary, and performance timings
"""

from __future__ import annotations

import logging
import time

from django.conf import settings
from django.core.cache import cache
from django.http import JsonResponse
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.views import APIView, exception_handler

from .serializers import RouteRequestSerializer
from .services.geocoding import GeocodingError, geocode, suggest_cities
from .services.optimizer import InfeasibleRouteError, optimize
from .services.routing import RoutingError, get_route
from .services.station_index import get_station_index

logger = logging.getLogger(__name__)


def api_exception_handler(exc, context):
    """
    Convert DRF exceptions into a consistent response format:

        {
            "error": "message"
        }
    """
    response = exception_handler(exc, context)

    if response is not None:
        detail = response.data

        if isinstance(detail, dict) and "detail" in detail:
            detail = detail["detail"]

        response.data = {"error": detail}

    return response


@api_view(["GET"])
def health(_request):
    """
    Health check endpoint.

    Returns:
        - Service status
        - Number of stations loaded
        - Vehicle configuration

    Useful for verifying that the station index has been initialized.
    """
    idx = get_station_index()

    return Response(
        {
            "status": "ok",
            "stations_loaded": len(idx),
            "vehicle": {
                "range_miles": settings.VEHICLE_RANGE_MILES,
                "mpg": settings.VEHICLE_MPG,
            },
        }
    )


@api_view(["GET"])
def cities(request):
    """
    City autocomplete endpoint.

    Example:
        GET /api/cities/?q=new&exclude=Chicago,%20IL

    Optional:
        exclude:
            Removes a previously selected city from the results so the
            origin and destination cannot be the same location.
    """
    q = request.GET.get("q", "")
    exclude = request.GET.get("exclude", "").strip()

    key = f"cities:{q.strip().lower()}"

    results = cache.get(key)

    if results is None:
        results = suggest_cities(q)
        cache.set(key, results, 3600)

    if exclude:
        results = [c for c in results if c != exclude]

    return Response({"cities": results})


class RouteView(APIView):
    """
    POST /api/route/

    Generates a route, computes the optimal fuel stops,
    and returns the estimated total fuel cost.
    """

    def post(self, request):
        serializer = RouteRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        start_q = serializer.validated_data["start"]
        finish_q = serializer.validated_data["finish"]

        timings: dict[str, float] = {}

        # ------------------------------------------------------------------
        # 1. Geocode origin and destination
        # ------------------------------------------------------------------
        t0 = time.perf_counter()

        try:
            start_pt = geocode(start_q)
            finish_pt = geocode(finish_q)

        except GeocodingError as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        timings["geocode_ms"] = round(
            (time.perf_counter() - t0) * 1000,
            1,
        )

        # ------------------------------------------------------------------
        # 2. Routing (single external API call)
        # ------------------------------------------------------------------
        t0 = time.perf_counter()

        try:
            route = get_route(
                start_pt.lat,
                start_pt.lon,
                finish_pt.lat,
                finish_pt.lon,
            )

        except RoutingError as exc:
            return Response(
                {"error": str(exc)},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        timings["routing_ms"] = round(
            (time.perf_counter() - t0) * 1000,
            1,
        )

        # ------------------------------------------------------------------
        # 3. Find stations near the route (local processing, no API calls)
        # ------------------------------------------------------------------
        t0 = time.perf_counter()

        index = get_station_index()
        candidates = index.stations_near_route(route.coords)

        timings["station_match_ms"] = round(
            (time.perf_counter() - t0) * 1000,
            1,
        )

        # ------------------------------------------------------------------
        # 4. Compute optimal fuel strategy
        # ------------------------------------------------------------------
        t0 = time.perf_counter()

        try:
            plan = optimize(
                candidates,
                route.distance_miles,
                range_miles=settings.VEHICLE_RANGE_MILES,
                mpg=settings.VEHICLE_MPG,
            )

        except InfeasibleRouteError as exc:
            return Response(
                {
                    "error": str(exc),
                    "largest_gap_miles": round(
                        exc.largest_gap or 0,
                        1,
                    ),
                },
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        timings["optimize_ms"] = round(
            (time.perf_counter() - t0) * 1000,
            1,
        )

        timings["total_ms"] = round(
            sum(timings.values()),
            1,
        )

        return Response(
            {
                "request": {
                    "start": start_q,
                    "finish": finish_q,
                },
                "endpoints": {
                    "start": start_pt.as_dict(),
                    "finish": finish_pt.as_dict(),
                },
                "route": {
                    "geometry": route.geojson(),
                    "bbox": route.bbox(),
                    "distance_miles": round(
                        route.distance_miles,
                        1,
                    ),
                    "duration_seconds": round(
                        route.duration_seconds,
                        0,
                    ),
                },
                "summary": {
                    **plan.as_dict(),
                    "currency": "USD",
                    "vehicle": {
                        "range_miles": settings.VEHICLE_RANGE_MILES,
                        "mpg": settings.VEHICLE_MPG,
                    },
                    "stations_considered": len(candidates),
                },
                "assumptions": [
                    (
                        f"Vehicle range is "
                        f"{settings.VEHICLE_RANGE_MILES:.0f} miles "
                        f"with fuel efficiency of "
                        f"{settings.VEHICLE_MPG:.0f} mpg."
                    ),
                    (
                        f"Total fuel consumption is calculated as "
                        f"distance ÷ {settings.VEHICLE_MPG:.0f} gallons."
                    ),
                    (
                        "All fuel purchases are assumed to occur at stations "
                        "along the route."
                    ),
                    (
                        "The initial fuel fill cost is based on the lowest-priced "
                        "station within range of the origin."
                    ),
                    (
                        f"A station is considered 'on route' if it lies within "
                        f"{settings.ROUTE_CORRIDOR_MILES:.0f} miles of the route."
                    ),
                    (
                        "Only fuel stations located within the United States "
                        "are considered."
                    ),
                ],
                "timings_ms": timings,
            }
        )


def api_404(request, exception=None):  # pragma: no cover
    """Custom 404 API response."""
    return JsonResponse(
        {"error": "Endpoint not found."},
        status=404,
    )
