import math
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.auth.models import User
from app.modules.location.connection_manager import location_ws_manager
from app.modules.location.models import EmployeeLocation
from app.modules.location.repository import LocationRepository
from app.modules.location.schemas import EmployeeLocationUpdateRequest
from app.modules.notifications.service import NotificationService


ACTIVE_TRACKING_BOOKING_STATUSES = {"accepted", "in_progress"}


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6_371_000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lam = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


class LocationTrackingService:
    def __init__(self, db: Session):
        self.db = db
        self.repository = LocationRepository(db)

    def _validate_employee_sharing_authority(
        self,
        employee_user: User,
        booking_id: str,
    ):
        employee = self.repository.get_employee_by_user_id(employee_user.id)
        if not employee:
            raise HTTPException(status_code=404, detail="Employee profile not found")
        if not employee.user or not employee.user.is_active:
            raise HTTPException(status_code=403, detail="Employee account is inactive")
        if employee.verification_status != "approved":
            raise HTTPException(status_code=403, detail="Employee verification is not approved")

        booking = self.repository.get_booking(booking_id)
        if not booking:
            raise HTTPException(status_code=404, detail="Booking not found")
        if booking.status not in ACTIVE_TRACKING_BOOKING_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Location sharing is not permitted when booking is '{booking.status}'",
            )
        if not booking.tracking_consent:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Customer has not enabled tracking consent for this booking",
            )

        assignment = self.repository.get_accepted_assignment(booking.id, employee.id)
        if not assignment:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not hold an accepted active assignment for this booking",
            )
        return employee, booking, assignment

    async def record_employee_location(
        self,
        employee_user: User,
        payload: EmployeeLocationUpdateRequest,
    ) -> dict:
        employee, booking, assignment = self._validate_employee_sharing_authority(
            employee_user,
            payload.booking_id,
        )

        if (
            payload.accuracy is not None
            and payload.accuracy > settings.LOCATION_MAX_ACCURACY_METERS
        ):
            raise HTTPException(
                status_code=400,
                detail="GPS accuracy is outside the acceptable threshold",
            )

        now = datetime.now(timezone.utc)
        recorded_at = _as_utc(payload.recorded_at) if payload.recorded_at else now

        existing = self.repository.get_latest_for_booking(booking.id)
        if existing:
            elapsed = (now - _as_utc(existing.received_at)).total_seconds()
            moved = _haversine_meters(
                float(existing.latitude),
                float(existing.longitude),
                payload.latitude,
                payload.longitude,
            )
            if (
                elapsed < settings.LOCATION_MIN_UPDATE_INTERVAL_SECONDS
                and moved < settings.LOCATION_MIN_MOVEMENT_METERS
            ):
                return {
                    "booking_id": booking.id,
                    "booking_status": booking.status,
                    "tracking_active": True,
                    "is_stale": False,
                    "latitude": existing.latitude,
                    "longitude": existing.longitude,
                    "accuracy": existing.accuracy,
                    "recorded_at": existing.recorded_at,
                    "received_at": existing.received_at,
                    "message": "Skipped duplicate update within threshold",
                }

        loc = self.repository.upsert_latest_location(
            employee_id=employee.id,
            booking_id=booking.id,
            assignment_id=assignment.id,
            latitude=payload.latitude,
            longitude=payload.longitude,
            accuracy=payload.accuracy,
            recorded_at=recorded_at,
        )

        arrival_event = None
        if booking.latitude is not None and booking.longitude is not None:
            distance_to_dest = _haversine_meters(
                payload.latitude,
                payload.longitude,
                float(booking.latitude),
                float(booking.longitude),
            )
            if distance_to_dest <= settings.LOCATION_ARRIVAL_RADIUS_METERS:
                notif_service = NotificationService(self.db)
                if not notif_service.has_booking_notification(
                    booking.customer_id,
                    booking.id,
                    "partner_arrived",
                ):
                    msg = (
                        f"Your SEVYA Care Partner has arrived within {int(round(distance_to_dest))}m "
                        f"of your service location ({booking.booking_reference})."
                    )
                    notif_service.create_notification(
                        user_id=booking.customer_id,
                        booking_id=booking.id,
                        notification_type="partner_arrived",
                        title="Care Partner Arrived",
                        message=msg,
                    )
                    arrival_event = {
                        "type": "partner_arrived",
                        "booking_id": booking.id,
                        "distance_meters": round(distance_to_dest, 1),
                        "title": "Care Partner Arrived",
                        "message": msg,
                    }

        self.repository.commit()

        event = {
            "type": "location_update",
            "booking_id": booking.id,
            "booking_status": booking.status,
            "tracking_active": True,
            "is_stale": False,
            "latitude": float(loc.latitude),
            "longitude": float(loc.longitude),
            "accuracy": loc.accuracy,
            "recorded_at": loc.recorded_at.isoformat(),
            "received_at": loc.received_at.isoformat(),
        }
        await location_ws_manager.broadcast_to_booking(booking.id, event)
        if arrival_event:
            await location_ws_manager.broadcast_to_booking(booking.id, arrival_event)
        return event

    async def stop_employee_sharing(self, employee_user: User, booking_id: str) -> dict:
        employee = self.repository.get_employee_by_user_id(employee_user.id)
        if not employee:
            raise HTTPException(status_code=404, detail="Employee profile not found")
        booking = self.repository.get_booking(booking_id)
        if not booking:
            raise HTTPException(status_code=404, detail="Booking not found")
        assignment = self.repository.get_accepted_assignment(booking.id, employee.id)
        if not assignment:
            raise HTTPException(status_code=403, detail="Not authorized for this booking")

        await location_ws_manager.broadcast_to_booking(
            booking.id,
            {"type": "sharing_stopped", "booking_id": booking.id, "tracking_active": False},
        )
        return {"message": "Location sharing stopped", "booking_id": booking.id}

    def get_latest_for_viewer(self, viewer: User, booking_id: str) -> dict:
        booking = self.repository.get_booking(booking_id)
        if not booking:
            raise HTTPException(status_code=404, detail="Booking not found")

        if viewer.role == "customer":
            if booking.customer_id != viewer.id:
                raise HTTPException(status_code=403, detail="Not authorized to view this booking location")
            if not booking.tracking_consent:
                raise HTTPException(status_code=403, detail="Tracking consent is not enabled")
        elif viewer.role == "employee":
            emp = self.repository.get_employee_by_user_id(viewer.id)
            if not emp or not self.repository.get_accepted_assignment(booking.id, emp.id):
                raise HTTPException(status_code=403, detail="Not authorized for this booking")
        elif viewer.role in {"organization", "organization_admin"}:
            from app.modules.organizations.repository import OrganizationRepository

            org = OrganizationRepository(self.db).get_by_owner_user_id(viewer.id)
            if not org or booking.organization_id != org.id:
                raise HTTPException(status_code=403, detail="Not authorized for this booking")
        elif viewer.role != "admin":
            raise HTTPException(status_code=403, detail="Insufficient permissions")

        if booking.status not in ACTIVE_TRACKING_BOOKING_STATUSES and viewer.role == "customer":
            return {
                "booking_id": booking.id,
                "booking_status": booking.status,
                "tracking_active": False,
                "is_stale": True,
                "message": "Live tracking is only available while an accepted service is active.",
            }

        loc: EmployeeLocation | None = self.repository.get_latest_for_booking(booking.id)
        if not loc:
            return {
                "booking_id": booking.id,
                "booking_status": booking.status,
                "tracking_active": booking.status in ACTIVE_TRACKING_BOOKING_STATUSES,
                "is_stale": True,
                "message": "Live location is currently unavailable.",
            }

        age = (datetime.now(timezone.utc) - _as_utc(loc.recorded_at)).total_seconds()
        is_stale = age > settings.LOCATION_STALE_AFTER_SECONDS
        return {
            "booking_id": booking.id,
            "booking_status": booking.status,
            "tracking_active": booking.status in ACTIVE_TRACKING_BOOKING_STATUSES,
            "is_stale": is_stale,
            "latitude": loc.latitude,
            "longitude": loc.longitude,
            "accuracy": loc.accuracy,
            "recorded_at": loc.recorded_at,
            "received_at": loc.received_at,
            "message": (
                "Live location is currently unavailable. Showing the last available update."
                if is_stale
                else None
            ),
        }
