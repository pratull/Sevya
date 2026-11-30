from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.modules.auth.models import User


class UserRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, user_id: str) -> Optional[User]:
        return self.db.get(User, user_id)

    def get_by_email(self, email: str) -> Optional[User]:
        statement = select(User).where(func.lower(User.email) == email.lower())
        return self.db.scalar(statement)

    def update_profile(self, user: User, updates: dict, profile_completed: bool) -> User:
        for field, value in updates.items():
            setattr(user, field, value)
        user.profile_completed = profile_completed
        user.updated_at = datetime.now(timezone.utc)
        self.db.flush()
        return user

    def list_users(
        self,
        page: int,
        page_size: int,
        role: str | None = None,
        is_active: bool | None = None,
        search: str | None = None,
    ) -> tuple[list[User], int]:
        filters = []
        if role is not None:
            filters.append(User.role == role)
        if is_active is not None:
            filters.append(User.is_active.is_(is_active))
        if search:
            pattern = f"%{search.strip()}%"
            filters.append(
                or_(
                    User.full_name.ilike(pattern),
                    User.mobile_number.ilike(pattern),
                )
            )

        count_stmt = select(func.count(User.id))
        data_stmt = select(User)
        if filters:
            count_stmt = count_stmt.where(*filters)
            data_stmt = data_stmt.where(*filters)

        total = self.db.scalar(count_stmt) or 0
        items = list(
            self.db.scalars(
                data_stmt.order_by(User.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
        )
        return items, total

    def update_status(self, user: User, is_active: bool) -> User:
        user.is_active = is_active
        user.updated_at = datetime.now(timezone.utc)
        self.db.flush()
        return user

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()

    def refresh(self, instance: User) -> None:
        self.db.refresh(instance)
