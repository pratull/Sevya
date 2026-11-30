from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.auth.models import User
from app.modules.notifications.models import Notification


class NotificationService:
    def __init__(self, db: Session):
        self.db = db

    def has_booking_notification(self, user_id: str, booking_id: str, notification_type: str) -> bool:
        existing = self.db.scalar(
            select(Notification.id).where(
                Notification.user_id == user_id,
                Notification.booking_id == booking_id,
                Notification.notification_type == notification_type,
            )
        )
        return existing is not None

    def create_notification(
        self,
        user_id: str,
        notification_type: str,
        title: str,
        message: str,
        booking_id: str | None = None,
        commit: bool = False,
    ) -> Notification:
        item = Notification(
            user_id=user_id,
            booking_id=booking_id,
            notification_type=notification_type,
            title=title,
            message=message,
            is_read=False,
        )
        self.db.add(item)
        if commit:
            self.db.commit()
            self.db.refresh(item)
        else:
            self.db.flush()
        return item

    def list_my_notifications(self, user: User, limit: int = 30) -> dict:
        items = list(
            self.db.scalars(
                select(Notification)
                .where(Notification.user_id == user.id)
                .order_by(Notification.created_at.desc())
                .limit(limit)
            ).all()
        )
        unread_count = (
            self.db.scalar(
                select(func.count(Notification.id)).where(
                    Notification.user_id == user.id,
                    Notification.is_read.is_(False),
                )
            )
            or 0
        )
        return {"items": items, "unread_count": unread_count}

    def mark_read(self, user: User, notification_id: str) -> Notification:
        item = self.db.get(Notification, notification_id)
        if not item:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")
        if item.user_id != user.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
        if not item.is_read:
            item.is_read = True
            item.read_at = datetime.now(timezone.utc)
            self.db.commit()
            self.db.refresh(item)
        return item

    def mark_all_read(self, user: User) -> dict:
        unread = list(
            self.db.scalars(
                select(Notification).where(
                    Notification.user_id == user.id,
                    Notification.is_read.is_(False),
                )
            ).all()
        )
        now = datetime.now(timezone.utc)
        for item in unread:
            item.is_read = True
            item.read_at = now
        self.db.commit()
        return {"marked_read": len(unread)}

    def notify_eligible_agents_for_booking(self, booking) -> int:
        from app.modules.employees.models import Employee

        eligible_user_ids = list(
            self.db.scalars(
                select(Employee.user_id)
                .join(Employee.user)
                .where(
                    User.is_active.is_(True),
                    Employee.verification_status == "approved",
                    Employee.is_available.is_(True),
                )
            ).all()
        )
        count = 0
        for uid in eligible_user_ids:
            if not self.has_booking_notification(uid, booking.id, "new_job_request"):
                self.create_notification(
                    user_id=uid,
                    booking_id=booking.id,
                    notification_type="new_job_request",
                    title="New Service Request Available",
                    message=(
                        f"{booking.service_name_snapshot} ({booking.booking_reference}) in "
                        f"{booking.city} on {booking.scheduled_date}. Open Available Jobs to claim."
                    ),
                )
                count += 1
        return count
