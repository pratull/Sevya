from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.services.models import Service


class ServiceRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, service_id: str) -> Optional[Service]:
        return self.db.get(Service, service_id)

    def get_by_slug(self, slug: str) -> Optional[Service]:
        return self.db.scalar(select(Service).where(Service.slug == slug))

    def create(self, **fields) -> Service:
        service = Service(**fields)
        self.db.add(service)
        self.db.flush()
        return service

    def update(self, service: Service, updates: dict) -> Service:
        for field, value in updates.items():
            setattr(service, field, value)
        service.updated_at = datetime.now(timezone.utc)
        self.db.flush()
        return service

    def list_services(
        self,
        page: int,
        page_size: int,
        category: str | None = None,
        is_active: bool | None = None,
        is_bookable: bool | None = None,
    ) -> tuple[list[Service], int]:
        filters = []
        if category is not None:
            filters.append(Service.category == category)
        if is_active is not None:
            filters.append(Service.is_active.is_(is_active))
        if is_bookable is not None:
            filters.append(Service.is_bookable.is_(is_bookable))

        count_stmt = select(func.count(Service.id))
        data_stmt = select(Service)
        if filters:
            count_stmt = count_stmt.where(*filters)
            data_stmt = data_stmt.where(*filters)

        total = self.db.scalar(count_stmt) or 0
        items = list(
            self.db.scalars(
                data_stmt.order_by(Service.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
        )
        return items, total

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()

    def refresh(self, instance: Service) -> None:
        self.db.refresh(instance)
