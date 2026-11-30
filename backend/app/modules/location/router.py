from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal, get_db
from app.core.dependencies import get_current_active_user, require_employee
from app.core.security import JWTError, decode_token
from app.infrastructure.maps.geocoding_provider import MapProviderUnavailableError
from app.infrastructure.maps.nominatim_provider import get_geocoding_provider
from app.infrastructure.maps.osrm_provider import get_routing_provider
from app.modules.auth.models import User
from app.modules.auth.repository import AuthRepository
from app.modules.location.connection_manager import location_ws_manager
from app.modules.location.schemas import (
    EmployeeLocationUpdateRequest,
    EmployeeStopSharingRequest,
    GeocodingResultSchema,
    LatestLocationResponse,
    MapConfigResponse,
    RouteResponseSchema,
)
from app.modules.location.service import LocationTrackingService


router = APIRouter()


@router.get("/config", response_model=MapConfigResponse)
def get_map_config():
    return {
        "map_tile_url": settings.MAP_TILE_URL,
        "map_attribution": settings.MAP_ATTRIBUTION,
        "min_update_interval_seconds": settings.LOCATION_MIN_UPDATE_INTERVAL_SECONDS,
        "min_movement_meters": settings.LOCATION_MIN_MOVEMENT_METERS,
        "max_accuracy_meters": settings.LOCATION_MAX_ACCURACY_METERS,
        "stale_after_seconds": settings.LOCATION_STALE_AFTER_SECONDS,
    }


@router.get("/geocode/search", response_model=list[GeocodingResultSchema])
async def geocode_search(
    q: str = Query(..., min_length=3, max_length=200),
    limit: int = Query(default=5, ge=1, le=10),
    _user: User = Depends(get_current_active_user),
):
    provider = get_geocoding_provider()
    try:
        results = await provider.search(q, limit=limit)
        return [r.__dict__ for r in results]
    except MapProviderUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/geocode/reverse", response_model=GeocodingResultSchema | None)
async def geocode_reverse(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lon: float = Query(..., ge=-180.0, le=180.0),
    _user: User = Depends(get_current_active_user),
):
    provider = get_geocoding_provider()
    try:
        result = await provider.reverse(lat, lon)
        return result.__dict__ if result else None
    except MapProviderUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/route", response_model=RouteResponseSchema)
async def get_route(
    start_lat: float = Query(..., ge=-90.0, le=90.0),
    start_lon: float = Query(..., ge=-180.0, le=180.0),
    end_lat: float = Query(..., ge=-90.0, le=90.0),
    end_lon: float = Query(..., ge=-180.0, le=180.0),
    _user: User = Depends(get_current_active_user),
):
    provider = get_routing_provider()
    try:
        route = await provider.get_route(start_lat, start_lon, end_lat, end_lon)
        return route.__dict__
    except MapProviderUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/employee/update", response_model=LatestLocationResponse)
async def post_employee_location(
    payload: EmployeeLocationUpdateRequest,
    employee_user: User = Depends(require_employee),
    db: Session = Depends(get_db),
):
    return await LocationTrackingService(db).record_employee_location(employee_user, payload)


@router.post("/employee/stop")
async def stop_employee_location(
    payload: EmployeeStopSharingRequest,
    employee_user: User = Depends(require_employee),
    db: Session = Depends(get_db),
):
    return await LocationTrackingService(db).stop_employee_sharing(employee_user, payload.booking_id)


@router.get("/bookings/{booking_id}/latest", response_model=LatestLocationResponse)
def get_latest_booking_location(
    booking_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    return LocationTrackingService(db).get_latest_for_viewer(current_user, booking_id)


def _authenticate_ws_token(token: str, db: Session) -> User | None:
    try:
        payload = decode_token(token)
    except JWTError:
        return None
    if payload.get("type") != "access":
        return None
    user_id = payload.get("sub")
    if not isinstance(user_id, str):
        return None
    user = AuthRepository(db).get_user_by_id(user_id)
    if not user or not user.is_active or not user.is_verified:
        return None
    return user


@router.websocket("/ws/employee")
async def employee_location_ws(websocket: WebSocket, db: Session = Depends(get_db)):
    await websocket.accept()
    try:
        auth_msg = await websocket.receive_json()
        if not isinstance(auth_msg, dict) or auth_msg.get("type") != "auth":
            await websocket.send_json({"type": "error", "detail": "Authentication frame required"})
            await websocket.close(code=4401)
            return

        user = _authenticate_ws_token(str(auth_msg.get("token") or ""), db)
        if not user or user.role != "employee":
            await websocket.send_json({"type": "error", "detail": "Unauthorized employee"})
            await websocket.close(code=4403)
            return

        await websocket.send_json({"type": "authenticated", "user_id": user.id})
        service = LocationTrackingService(db)

        while True:
            msg = await websocket.receive_json()
            msg_type = msg.get("type")
            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})
                continue
            if msg_type == "stop":
                await service.stop_employee_sharing(user, str(msg.get("booking_id") or ""))
                await websocket.send_json({"type": "stopped"})
                continue
            if msg_type == "location":
                try:
                    payload = EmployeeLocationUpdateRequest(
                        booking_id=msg["booking_id"],
                        latitude=msg["latitude"],
                        longitude=msg["longitude"],
                        accuracy=msg.get("accuracy"),
                        recorded_at=msg.get("recorded_at"),
                    )
                    res = await service.record_employee_location(user, payload)
                    await websocket.send_json({"type": "ack", "data": res})
                except Exception as exc:
                    detail = getattr(exc, "detail", str(exc))
                    await websocket.send_json({"type": "error", "detail": detail})
    except WebSocketDisconnect:
        pass


@router.websocket("/ws/customer/{booking_id}")
async def customer_tracking_ws(websocket: WebSocket, booking_id: str, db: Session = Depends(get_db)):
    await websocket.accept()
    subscribed = False
    try:
        auth_msg = await websocket.receive_json()
        if not isinstance(auth_msg, dict) or auth_msg.get("type") != "auth":
            await websocket.send_json({"type": "error", "detail": "Authentication frame required"})
            await websocket.close(code=4401)
            return

        user = _authenticate_ws_token(str(auth_msg.get("token") or ""), db)
        if not user:
            await websocket.send_json({"type": "error", "detail": "Unauthorized"})
            await websocket.close(code=4401)
            return

        service = LocationTrackingService(db)
        try:
            latest = service.get_latest_for_viewer(user, booking_id)
        except HTTPException as exc:
            await websocket.send_json({"type": "error", "detail": exc.detail})
            await websocket.close(code=4403)
            return

        await location_ws_manager.subscribe_viewer(booking_id, websocket)
        subscribed = True
        await websocket.send_json(
            {
                "type": "location_snapshot",
                "booking_id": latest["booking_id"],
                "booking_status": latest["booking_status"],
                "tracking_active": latest["tracking_active"],
                "is_stale": latest["is_stale"],
                "latitude": float(latest["latitude"]) if latest.get("latitude") is not None else None,
                "longitude": float(latest["longitude"]) if latest.get("longitude") is not None else None,
                "accuracy": latest.get("accuracy"),
                "recorded_at": latest["recorded_at"].isoformat() if latest.get("recorded_at") else None,
                "message": latest.get("message"),
            }
        )

        while True:
            msg = await websocket.receive_json()
            if msg.get("type") == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    finally:
        if subscribed:
            location_ws_manager.unsubscribe_viewer(booking_id, websocket)
