from datetime import date

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.modules.auth.models import User
from app.modules.bookings.schemas import (
    BookingAdminDetailResponse,
    BookingAssignRequest,
    BookingAssignmentResponse,
    BookingCancelRequest,
    BookingCreateRequest,
    BookingRateRequest,
    BookingResponse,
    BookingStatus,
    BookingStatusUpdateRequest,
    EmployeeAssignmentResponseRequest,
    EmployeeBookingStatusUpdateRequest,
    PaginatedBookingsAdminResponse,
    PaginatedBookingsResponse,
)
from app.modules.bookings.service import BookingService
from app.modules.employees.schemas import EmployeeResponse


router = APIRouter()


# -------------------------
# ADMIN ENDPOINTS (Declared before /{booking_id})
# -------------------------


@router.get("/admin", response_model=PaginatedBookingsAdminResponse)
def list_admin_bookings(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status_filter: BookingStatus | None = Query(default=None, alias="status"),
    scheduled_date: date | None = Query(default=None),
    service_id: str | None = Query(default=None),
    customer_mobile: str | None = Query(default=None),
    booking_reference: str | None = Query(default=None),
    _admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return BookingService(db).list_admin_bookings(
        page=page,
        page_size=page_size,
        status_filter=status_filter,
        scheduled_date=scheduled_date,
        service_id=service_id,
        customer_mobile=customer_mobile,
        booking_reference=booking_reference,
    )


@router.get("/admin/analytics")
def get_admin_analytics(
    _admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return BookingService(db).get_admin_analytics()


@router.get("/admin/{booking_id}", response_model=BookingAdminDetailResponse)
def get_admin_booking(
    booking_id: str,
    _admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return BookingService(db).get_admin_booking(booking_id)


@router.patch("/admin/{booking_id}/status", response_model=BookingAdminDetailResponse)
def admin_update_booking_status(
    booking_id: str,
    payload: BookingStatusUpdateRequest,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return BookingService(db).admin_update_status(admin_user, booking_id, payload)


@router.post("/admin/{booking_id}/assign", response_model=BookingAdminDetailResponse)
def assign_employee(
    booking_id: str,
    payload: BookingAssignRequest,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return BookingService(db).assign_employee(admin_user, booking_id, payload)


@router.post("/admin/{booking_id}/reassign", response_model=BookingAdminDetailResponse)
def reassign_employee(
    booking_id: str,
    payload: BookingAssignRequest,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return BookingService(db).reassign_employee(admin_user, booking_id, payload)


@router.get("/admin/{booking_id}/assignments", response_model=list[BookingAssignmentResponse])
def list_booking_assignments(
    booking_id: str,
    _admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return BookingService(db).list_assignments(booking_id)


@router.get("/admin/{booking_id}/eligible-employees", response_model=list[EmployeeResponse])
def list_eligible_employees(
    booking_id: str,
    _admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return BookingService(db).get_eligible_employees(booking_id)


# -------------------------
# EMPLOYEE ENDPOINTS (Declared before /{booking_id})
# -------------------------


@router.get("/employee/available", response_model=PaginatedBookingsResponse)
def list_available_jobs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    employee_user: User = Depends(require_roles("employee")),
    db: Session = Depends(get_db),
):
    return BookingService(db).list_available_jobs(
        employee_user=employee_user,
        page=page,
        page_size=page_size,
    )


@router.post("/employee/{booking_id}/claim", response_model=BookingResponse)
def claim_available_job(
    booking_id: str,
    employee_user: User = Depends(require_roles("employee")),
    db: Session = Depends(get_db),
):
    return BookingService(db).claim_booking(employee_user, booking_id)


@router.get("/employee/my", response_model=PaginatedBookingsResponse)
def list_employee_bookings(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status_filter: BookingStatus | None = Query(default=None, alias="status"),
    employee_user: User = Depends(require_roles("employee")),
    db: Session = Depends(get_db),
):
    return BookingService(db).list_employee_bookings(
        employee_user=employee_user,
        page=page,
        page_size=page_size,
        status_filter=status_filter,
    )


@router.get("/employee/{booking_id}", response_model=BookingResponse)
def get_employee_booking(
    booking_id: str,
    employee_user: User = Depends(require_roles("employee")),
    db: Session = Depends(get_db),
):
    return BookingService(db).get_employee_booking(employee_user, booking_id)


@router.patch("/employee/{booking_id}/response", response_model=BookingResponse)
def respond_to_assignment(
    booking_id: str,
    payload: EmployeeAssignmentResponseRequest,
    employee_user: User = Depends(require_roles("employee")),
    db: Session = Depends(get_db),
):
    return BookingService(db).respond_to_assignment(employee_user, booking_id, payload)


@router.patch("/employee/{booking_id}/status", response_model=BookingResponse)
def employee_update_booking_status(
    booking_id: str,
    payload: EmployeeBookingStatusUpdateRequest,
    employee_user: User = Depends(require_roles("employee")),
    db: Session = Depends(get_db),
):
    return BookingService(db).employee_update_status(employee_user, booking_id, payload)


# -------------------------
# CUSTOMER ENDPOINTS
# -------------------------


@router.post("", status_code=status.HTTP_201_CREATED, response_model=BookingResponse)
def create_booking(
    payload: BookingCreateRequest,
    customer: User = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
):
    return BookingService(db).create_booking(customer, payload)


@router.get("/my", response_model=PaginatedBookingsResponse)
def list_my_bookings(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status_filter: BookingStatus | None = Query(default=None, alias="status"),
    customer: User = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
):
    return BookingService(db).list_my_bookings(
        customer=customer,
        page=page,
        page_size=page_size,
        status_filter=status_filter,
    )


@router.get("/{booking_id}", response_model=BookingResponse)
def get_my_booking(
    booking_id: str,
    customer: User = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
):
    return BookingService(db).get_my_booking(customer, booking_id)


@router.patch("/{booking_id}/cancel", response_model=BookingResponse)
def cancel_my_booking(
    booking_id: str,
    payload: BookingCancelRequest,
    customer: User = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
):
    return BookingService(db).cancel_my_booking(customer, booking_id, payload)


@router.post("/{booking_id}/rate", response_model=BookingResponse)
def rate_my_booking(
    booking_id: str,
    payload: BookingRateRequest,
    customer: User = Depends(require_roles("customer")),
    db: Session = Depends(get_db),
):
    return BookingService(db).rate_booking(customer, booking_id, payload)
