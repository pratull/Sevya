from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_active_user, require_roles
from app.modules.auth.models import User
from app.modules.users.schemas import (
    PaginatedUsersResponse,
    UserProfileResponse,
    UserProfileUpdateRequest,
    UserRole,
    UserStatusUpdateRequest,
)
from app.modules.users.service import UserService


router = APIRouter()


@router.get("/me", response_model=UserProfileResponse)
def get_my_profile(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    return UserService(db).get_my_profile(current_user)


@router.put("/me", response_model=UserProfileResponse)
def update_my_profile(
    payload: UserProfileUpdateRequest,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    return UserService(db).update_my_profile(current_user, payload)


@router.get("", response_model=PaginatedUsersResponse)
def list_users(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    role: UserRole | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    search: str | None = Query(default=None, min_length=1, max_length=100),
    _admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return UserService(db).list_users(
        page=page,
        page_size=page_size,
        role=role,
        is_active=is_active,
        search=search,
    )


@router.get("/{user_id}", response_model=UserProfileResponse)
def get_user_by_id(
    user_id: str,
    _admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return UserService(db).get_user_by_id(user_id)


@router.patch("/{user_id}/status", response_model=UserProfileResponse)
def update_user_status(
    user_id: str,
    payload: UserStatusUpdateRequest,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return UserService(db).update_user_status(admin_user, user_id, payload)
