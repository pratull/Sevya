from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.modules.auth.models import User
from app.modules.services.schemas import (
    PaginatedServicesAdminResponse,
    PaginatedServicesPublicResponse,
    ServiceAdminResponse,
    ServiceBookabilityUpdateRequest,
    ServiceCategory,
    ServiceCreateRequest,
    ServicePublicResponse,
    ServiceStatusUpdateRequest,
    ServiceUpdateRequest,
)
from app.modules.services.service import ServiceManagementService


router = APIRouter()


# -------------------------
# ADMIN ENDPOINTS
# (Declared before /{service_id} so "/admin" is never matched as a service_id.)
# -------------------------


@router.post("", status_code=status.HTTP_201_CREATED, response_model=ServiceAdminResponse)
def create_service(
    payload: ServiceCreateRequest,
    _admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return ServiceManagementService(db).create_service(payload)


@router.get("/admin", response_model=PaginatedServicesAdminResponse)
def list_admin_services(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    category: ServiceCategory | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    _admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return ServiceManagementService(db).list_admin_services(
        page=page,
        page_size=page_size,
        category=category,
        is_active=is_active,
    )


@router.get("/admin/{service_id}", response_model=ServiceAdminResponse)
def get_admin_service(
    service_id: str,
    _admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return ServiceManagementService(db).get_admin_service(service_id)


@router.put("/{service_id}", response_model=ServiceAdminResponse)
def update_service(
    service_id: str,
    payload: ServiceUpdateRequest,
    _admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return ServiceManagementService(db).update_service(service_id, payload)


@router.patch("/{service_id}/status", response_model=ServiceAdminResponse)
def update_service_status(
    service_id: str,
    payload: ServiceStatusUpdateRequest,
    _admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return ServiceManagementService(db).update_status(service_id, payload)


@router.patch("/{service_id}/bookability", response_model=ServiceAdminResponse)
def update_service_bookability(
    service_id: str,
    payload: ServiceBookabilityUpdateRequest,
    _admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return ServiceManagementService(db).update_bookability(service_id, payload)


# -------------------------
# CUSTOMER / PUBLIC ENDPOINTS
# -------------------------


@router.get("", response_model=PaginatedServicesPublicResponse)
def list_public_services(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    category: ServiceCategory | None = Query(default=None),
    db: Session = Depends(get_db),
):
    return ServiceManagementService(db).list_public_services(
        page=page,
        page_size=page_size,
        category=category,
    )


@router.get("/{service_id}", response_model=ServicePublicResponse)
def get_public_service(
    service_id: str,
    db: Session = Depends(get_db),
):
    return ServiceManagementService(db).get_public_service(service_id)
