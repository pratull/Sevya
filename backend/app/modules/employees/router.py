from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.modules.auth.models import User
from app.modules.employees.schemas import (
    DocumentType,
    EmployeeAdminUpdateRequest,
    EmployeeAvailabilityUpdateRequest,
    EmployeeCreateRequest,
    EmployeeDocumentResponse,
    EmployeeDocumentReviewRequest,
    EmployeeResponse,
    EmployeeSelfUpdateRequest,
    EmployeeStatusUpdateRequest,
    EmployeeVerificationRequest,
    PaginatedEmployeesResponse,
    VerificationStatus,
)
from app.modules.employees.service import EmployeeService


router = APIRouter()


# -------------------------
# EMPLOYEE SELF-SERVICE ENDPOINTS
# (Declared before /{employee_id} so "me" is never matched as an ID.)
# -------------------------


@router.get("/me", response_model=EmployeeResponse)
def get_my_employee_profile(
    current_user: User = Depends(require_roles("employee")),
    db: Session = Depends(get_db),
):
    return EmployeeService(db).get_my_employee_profile(current_user)


@router.put("/me", response_model=EmployeeResponse)
def update_my_employee_profile(
    payload: EmployeeSelfUpdateRequest,
    current_user: User = Depends(require_roles("employee")),
    db: Session = Depends(get_db),
):
    return EmployeeService(db).update_my_employee_profile(current_user, payload)


@router.post(
    "/me/documents",
    status_code=status.HTTP_201_CREATED,
    response_model=EmployeeDocumentResponse,
)
async def upload_my_document(
    document_type: DocumentType = Form(...),
    document_number: str | None = Form(default=None, max_length=100),
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles("employee")),
    db: Session = Depends(get_db),
):
    return await EmployeeService(db).upload_my_document(
        current_user=current_user,
        document_type=document_type,
        document_number=document_number,
        file=file,
    )


@router.get("/me/documents", response_model=list[EmployeeDocumentResponse])
def list_my_documents(
    current_user: User = Depends(require_roles("employee")),
    db: Session = Depends(get_db),
):
    return EmployeeService(db).list_my_documents(current_user)


@router.patch("/me/availability", response_model=EmployeeResponse)
def update_my_availability(
    payload: EmployeeAvailabilityUpdateRequest,
    current_user: User = Depends(require_roles("employee")),
    db: Session = Depends(get_db),
):
    return EmployeeService(db).update_my_availability(current_user, payload)


# -------------------------
# ADMIN ENDPOINTS
# -------------------------


@router.post("", status_code=status.HTTP_201_CREATED, response_model=EmployeeResponse)
def create_employee(
    payload: EmployeeCreateRequest,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return EmployeeService(db).create_employee(admin_user, payload)


@router.get("", response_model=PaginatedEmployeesResponse)
def list_employees(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, min_length=1, max_length=100),
    verification_status: VerificationStatus | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    is_available: bool | None = Query(default=None),
    _admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return EmployeeService(db).list_employees(
        page=page,
        page_size=page_size,
        search=search,
        verification_status=verification_status,
        is_active=is_active,
        is_available=is_available,
    )


@router.get("/{employee_id}", response_model=EmployeeResponse)
def get_employee_by_id(
    employee_id: str,
    _admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return EmployeeService(db).get_employee_by_id(employee_id)


@router.patch("/{employee_id}", response_model=EmployeeResponse)
def admin_update_employee(
    employee_id: str,
    payload: EmployeeAdminUpdateRequest,
    _admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return EmployeeService(db).admin_update_employee(employee_id, payload)


@router.patch("/{employee_id}/verification", response_model=EmployeeResponse)
def verify_employee(
    employee_id: str,
    payload: EmployeeVerificationRequest,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return EmployeeService(db).verify_employee(admin_user, employee_id, payload)


@router.patch("/{employee_id}/status", response_model=EmployeeResponse)
def update_employee_status(
    employee_id: str,
    payload: EmployeeStatusUpdateRequest,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return EmployeeService(db).update_employee_status(admin_user, employee_id, payload)


@router.get("/{employee_id}/documents", response_model=list[EmployeeDocumentResponse])
def list_employee_documents_for_admin(
    employee_id: str,
    _admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return EmployeeService(db).list_employee_documents_for_admin(employee_id)


@router.patch("/{employee_id}/documents/{document_id}", response_model=EmployeeDocumentResponse)
def review_employee_document(
    employee_id: str,
    document_id: str,
    payload: EmployeeDocumentReviewRequest,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return EmployeeService(db).review_employee_document(
        admin_user=admin_user,
        employee_id=employee_id,
        document_id=document_id,
        payload=payload,
    )
