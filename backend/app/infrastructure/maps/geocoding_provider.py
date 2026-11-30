from abc import ABC, abstractmethod
from dataclasses import dataclass


class MapProviderUnavailableError(Exception):
    """Raised when an upstream geocoding or routing provider is unreachable."""


@dataclass
class GeocodingResult:
    display_name: str
    latitude: float
    longitude: float
    address_line: str | None = None
    area: str | None = None
    city: str | None = None
    state: str | None = None
    pincode: str | None = None


class GeocodingProvider(ABC):
    @abstractmethod
    async def search(self, query: str, limit: int = 5) -> list[GeocodingResult]:
        raise NotImplementedError

    @abstractmethod
    async def reverse(self, latitude: float, longitude: float) -> GeocodingResult | None:
        raise NotImplementedError
