from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class MapConfigResponse(BaseModel):
    map_tile_url: str
    map_attribution: str
    min_update_interval_seconds: int
    min_movement_meters: float
    max_accuracy_meters: float
    stale_after_seconds: int


class GeocodingResultSchema(BaseModel):
    display_name: str
    latitude: float
    longitude: float
    address_line: str | None = None
    area: str | None = None
    city: str | None = None
    state: str | None = None
    pincode: str | None = None


class RouteResponseSchema(BaseModel):
    distance_meters: float
    duration_seconds: float
    geometry_coordinates: list[list[float]]
    provider: str


class EmployeeLocationUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    booking_id: str = Field(min_length=1, max_length=36)
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    accuracy: float | None = Field(default=None, ge=0.0)
    recorded_at: datetime | None = None


class EmployeeStopSharingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    booking_id: str = Field(min_length=1, max_length=36)


class LatestLocationResponse(BaseModel):
    booking_id: str
    booking_status: str
    tracking_active: bool
    is_stale: bool
    latitude: Decimal | None = None
    longitude: Decimal | None = None
    accuracy: float | None = None
    recorded_at: datetime | None = None
    received_at: datetime | None = None
    message: str | None = None
