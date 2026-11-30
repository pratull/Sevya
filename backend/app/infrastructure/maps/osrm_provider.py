import httpx

from app.core.config import settings
from app.infrastructure.maps.geocoding_provider import MapProviderUnavailableError
from app.infrastructure.maps.routing_provider import RouteResult, RoutingProvider


class OSRMRoutingProvider(RoutingProvider):
    """OSRM prototype routing provider returning road geometry, distance, and duration."""

    async def get_route(
        self,
        start_lat: float,
        start_lon: float,
        end_lat: float,
        end_lon: float,
    ) -> RouteResult:
        base = settings.ROUTING_BASE_URL.rstrip("/")
        url = f"{base}/route/v1/driving/{start_lon},{start_lat};{end_lon},{end_lat}"
        params = {"overview": "full", "geometries": "geojson"}
        headers = {"User-Agent": settings.GEOCODING_USER_AGENT}

        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(url, params=params, headers=headers)
                resp.raise_for_status()
                payload = resp.json()
        except Exception as exc:
            raise MapProviderUnavailableError(f"Routing service unavailable: {exc}") from exc

        routes = payload.get("routes") or []
        if payload.get("code") != "Ok" or not routes:
            raise MapProviderUnavailableError("No driving route found between coordinates")

        route = routes[0]
        raw_coords = (route.get("geometry") or {}).get("coordinates") or []
        # Convert GeoJSON [lon, lat] -> Leaflet [lat, lon].
        lat_lon_coords = [[float(c[1]), float(c[0])] for c in raw_coords if len(c) >= 2]
        return RouteResult(
            distance_meters=float(route["distance"]),
            duration_seconds=float(route["duration"]),
            geometry_coordinates=lat_lon_coords,
            provider=settings.ROUTING_PROVIDER,
        )


def get_routing_provider() -> RoutingProvider:
    if settings.ROUTING_PROVIDER == "osrm":
        return OSRMRoutingProvider()
    raise MapProviderUnavailableError(f"Unsupported routing provider: {settings.ROUTING_PROVIDER}")
