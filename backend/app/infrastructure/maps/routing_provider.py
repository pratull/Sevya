from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class RouteResult:
    distance_meters: float
    duration_seconds: float
    geometry_coordinates: list[list[float]]  # [[lat, lon], ...] for Leaflet polyline
    provider: str


class RoutingProvider(ABC):
    @abstractmethod
    async def get_route(
        self,
        start_lat: float,
        start_lon: float,
        end_lat: float,
        end_lon: float,
    ) -> RouteResult:
        raise NotImplementedError
