import asyncio
import time

import httpx

from app.core.config import settings
from app.infrastructure.maps.geocoding_provider import (
    GeocodingProvider,
    GeocodingResult,
    MapProviderUnavailableError,
)


class NominatimGeocodingProvider(GeocodingProvider):
    """
    OpenStreetMap Nominatim provider respecting public usage policy:
    - Explicit search submission only (no autocomplete).
    - Global rate limit <= 1 request per second.
    - In-memory TTL cache for repeated queries.
    """

    _rate_lock = asyncio.Lock()
    _last_request_ts: float = 0.0
    _cache: dict[str, tuple[float, object]] = {}
    _cache_ttl_seconds: float = 300.0

    async def _throttle(self) -> None:
        async with self._rate_lock:
            now = time.monotonic()
            elapsed = now - self._last_request_ts
            if elapsed < 1.05:
                await asyncio.sleep(1.05 - elapsed)
            NominatimGeocodingProvider._last_request_ts = time.monotonic()

    @staticmethod
    def _parse_address(item: dict) -> GeocodingResult:
        addr = item.get("address") or {}
        road = addr.get("road") or addr.get("pedestrian") or addr.get("residential")
        house = addr.get("house_number")
        address_line = " ".join(part for part in (house, road) if part) or None
        area = addr.get("suburb") or addr.get("neighbourhood") or addr.get("quarter")
        city = addr.get("city") or addr.get("town") or addr.get("village") or addr.get("state_district")
        state = addr.get("state")
        pincode = addr.get("postcode")
        return GeocodingResult(
            display_name=item.get("display_name", ""),
            latitude=float(item["lat"]),
            longitude=float(item["lon"]),
            address_line=address_line,
            area=area,
            city=city,
            state=state,
            pincode=pincode,
        )

    async def search(self, query: str, limit: int = 5) -> list[GeocodingResult]:
        cache_key = f"search:{query.strip().lower()}:{limit}"
        cached = self._cache.get(cache_key)
        if cached and (time.monotonic() - cached[0]) < self._cache_ttl_seconds:
            return cached[1]  # type: ignore[return-value]

        await self._throttle()
        params = {
            "q": query.strip(),
            "format": "jsonv2",
            "addressdetails": 1,
            "limit": limit,
            "accept-language": settings.GEOCODING_LANGUAGE,
        }
        headers = {
            "User-Agent": settings.GEOCODING_USER_AGENT,
            "Accept-Language": settings.GEOCODING_LANGUAGE,
        }
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(
                    f"{settings.GEOCODING_BASE_URL.rstrip('/')}/search",
                    params=params,
                    headers=headers,
                )
                resp.raise_for_status()
                items = resp.json()
        except Exception as exc:
            raise MapProviderUnavailableError(f"Geocoding search unavailable: {exc}") from exc

        results = [self._parse_address(item) for item in items if "lat" in item and "lon" in item]
        self._cache[cache_key] = (time.monotonic(), results)
        return results

    async def reverse(self, latitude: float, longitude: float) -> GeocodingResult | None:
        cache_key = f"reverse:{round(latitude, 5)}:{round(longitude, 5)}"
        cached = self._cache.get(cache_key)
        if cached and (time.monotonic() - cached[0]) < self._cache_ttl_seconds:
            return cached[1]  # type: ignore[return-value]

        await self._throttle()
        params = {
            "lat": latitude,
            "lon": longitude,
            "format": "jsonv2",
            "addressdetails": 1,
            "accept-language": settings.GEOCODING_LANGUAGE,
        }
        headers = {
            "User-Agent": settings.GEOCODING_USER_AGENT,
            "Accept-Language": settings.GEOCODING_LANGUAGE,
        }
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(
                    f"{settings.GEOCODING_BASE_URL.rstrip('/')}/reverse",
                    params=params,
                    headers=headers,
                )
                resp.raise_for_status()
                item = resp.json()
        except Exception as exc:
            raise MapProviderUnavailableError(f"Reverse geocoding unavailable: {exc}") from exc

        if not item or "lat" not in item or "lon" not in item:
            return None
        parsed = self._parse_address(item)
        self._cache[cache_key] = (time.monotonic(), parsed)
        return parsed


def get_geocoding_provider() -> GeocodingProvider:
    if settings.GEOCODING_PROVIDER == "nominatim":
        return NominatimGeocodingProvider()
    raise MapProviderUnavailableError(f"Unsupported geocoding provider: {settings.GEOCODING_PROVIDER}")
