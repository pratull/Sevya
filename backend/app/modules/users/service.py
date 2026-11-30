import logging
import math

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.auth.models import User
from app.modules.users.repository import UserRepository
from app.modules.users.schemas import (
    UserProfileUpdateRequest,
    UserStatusUpdateRequest,
)


logger = logging.getLogger(__name__)


def _is_profile_complete(user: User, pending_updates: dict) -> bool:
    """Determine whether all core profile fields are populated after applying updates."""
    required_fields = ("full_name", "email", "address_line", "city", "state", "pincode")
    for field in required_fields:
        value = pending_updates[field] if field in pending_updates else getattr(user, field)
        if not value:
            return False
    return True


class UserService:
    def __init__(self, db: Session):
        self.db = db
        self.repository = UserRepository(db)

    def get_my_profile(self, current_user: User) -> User:
        return current_user

    def update_my_profile(self, current_user: User, payload: UserProfileUpdateRequest) -> User:
        updates = payload.model_dump(exclude_unset=True)

        if "email" in updates and updates["email"] is not None:
            normalized_email = str(updates["email"]).strip().lower()
            updates["email"] = normalized_email
            existing = self.repository.get_by_email(normalized_email)
            if existing and existing.id != current_user.id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Email address is already in use",
                )

        profile_completed = _is_profile_complete(current_user, updates)

        try:
            updated_user = self.repository.update_profile(
                current_user,
                updates=updates,
                profile_completed=profile_completed,
            )
            self.repository.commit()
            self.repository.refresh(updated_user)
            return updated_user
        except IntegrityError:
            self.repository.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Profile update conflicts with an existing record",
            )

    def list_users(
        self,
        page: int,
        page_size: int,
        role: str | None = None,
        is_active: bool | None = None,
        search: str | None = None,
    ) -> dict:
        items, total = self.repository.list_users(
            page=page,
            page_size=page_size,
            role=role,
            is_active=is_active,
            search=search,
        )
        total_pages = math.ceil(total / page_size) if total > 0 else 0
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        }

    def get_user_by_id(self, user_id: str) -> User:
        user = self.repository.get_by_id(user_id)
        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found",
            )
        return user

    def update_user_status(
        self,
        admin_user: User,
        user_id: str,
        payload: UserStatusUpdateRequest,
    ) -> User:
        target_user = self.get_user_by_id(user_id)

        if target_user.id == admin_user.id and not payload.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Admins cannot deactivate their own account",
            )

        previous_status = target_user.is_active
        updated_user = self.repository.update_status(target_user, payload.is_active)
        self.repository.commit()
        self.repository.refresh(updated_user)

        logger.info(
            "AUDIT user_status_change admin_id=%s target_user_id=%s old_is_active=%s new_is_active=%s reason=%s",
            admin_user.id,
            target_user.id,
            previous_status,
            payload.is_active,
            payload.reason,
        )
        return updated_user
