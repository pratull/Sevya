from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_active_user
from app.modules.auth.models import User
from app.modules.notifications.schemas import NotificationListResponse, NotificationResponse
from app.modules.notifications.service import NotificationService


router = APIRouter()


@router.get("/my", response_model=NotificationListResponse)
def list_my_notifications(
    limit: int = Query(default=30, ge=1, le=100),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    return NotificationService(db).list_my_notifications(current_user, limit=limit)


@router.patch("/{notification_id}/read", response_model=NotificationResponse)
def mark_notification_read(
    notification_id: str,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    return NotificationService(db).mark_read(current_user, notification_id)


@router.post("/read-all")
def mark_all_notifications_read(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    return NotificationService(db).mark_all_read(current_user)
