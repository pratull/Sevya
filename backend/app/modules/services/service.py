import math

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.services.models import Service
from app.modules.services.repository import ServiceRepository
from app.modules.services.schemas import (
    ServiceBookabilityUpdateRequest,
    ServiceCreateRequest,
    ServiceStatusUpdateRequest,
    ServiceUpdateRequest,
)


class ServiceManagementService:
    def __init__(self, db: Session):
        self.db = db
        self.repository = ServiceRepository(db)

    def create_service(self, payload: ServiceCreateRequest) -> Service:
        if self.repository.get_by_slug(payload.slug):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Service with this slug already exists",
            )

        try:
            service = self.repository.create(**payload.model_dump())
            self.repository.commit()
            self.repository.refresh(service)
            return service
        except IntegrityError:
            self.repository.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Service creation conflicts with an existing record",
            )

    def list_admin_services(
        self,
        page: int,
        page_size: int,
        category: str | None = None,
        is_active: bool | None = None,
    ) -> dict:
        items, total = self.repository.list_services(
            page=page,
            page_size=page_size,
            category=category,
            is_active=is_active,
        )
        total_pages = math.ceil(total / page_size) if total > 0 else 0
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        }

    def get_admin_service(self, service_id: str) -> Service:
        service = self.repository.get_by_id(service_id)
        if not service:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Service not found",
            )
        return service

    def update_service(self, service_id: str, payload: ServiceUpdateRequest) -> Service:
        service = self.get_admin_service(service_id)
        updates = payload.model_dump(exclude_unset=True)

        if "slug" in updates and updates["slug"] is not None:
            existing = self.repository.get_by_slug(updates["slug"])
            if existing and existing.id != service.id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Service with this slug already exists",
                )

        try:
            updated = self.repository.update(service, updates)
            self.repository.commit()
            self.repository.refresh(updated)
            return updated
        except IntegrityError:
            self.repository.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Service update conflicts with an existing record",
            )

    def update_status(self, service_id: str, payload: ServiceStatusUpdateRequest) -> Service:
        service = self.get_admin_service(service_id)
        updated = self.repository.update(service, {"is_active": payload.is_active})
        self.repository.commit()
        self.repository.refresh(updated)
        return updated

    def update_bookability(
        self,
        service_id: str,
        payload: ServiceBookabilityUpdateRequest,
    ) -> Service:
        service = self.get_admin_service(service_id)
        updated = self.repository.update(service, {"is_bookable": payload.is_bookable})
        self.repository.commit()
        self.repository.refresh(updated)
        return updated

    def list_public_services(
        self,
        page: int,
        page_size: int,
        category: str | None = None,
    ) -> dict:
        items, total = self.repository.list_services(
            page=page,
            page_size=page_size,
            category=category,
            is_active=True,
            is_bookable=True,
        )
        total_pages = math.ceil(total / page_size) if total > 0 else 0
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        }

    def get_public_service(self, service_id: str) -> Service:
        service = self.repository.get_by_id(service_id)
        if not service or not service.is_active or not service.is_bookable:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Service not found or unavailable",
            )
        return service
