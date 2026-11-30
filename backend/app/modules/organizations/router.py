from datetime import date

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_organization_admin, require_roles
from app.modules.auth.models import User
from app.modules.bookings.schemas import BookingAssignmentResponse, BookingResponse, PaginatedBookingsResponse
from app.modules.employees.schemas import (
    DocumentType,
    EmployeeDocumentResponse,
    EmployeeResponse,
    PaginatedEmployeesResponse,
)
from app.modules.organizations.schemas import (
    AdminLedgerStatusUpdateRequest,
    FinancialLedgerEntryResponse,
    OrganizationApplyRequest,
    OrganizationBookingAssignRequest,
    OrganizationCreateRequest,
    OrganizationEmployeeCreateRequest,
    OrganizationEmployeeStatusRequest,
    OrganizationEmployeeUpdateRequest,
    OrganizationFinancialConfigRequest,
    OrganizationProfileUpdateRequest,
    OrganizationResponse,
    OrganizationStatus,
    OrganizationStatusUpdateRequest,
    PaginatedOrganizationsResponse,
    SettlementRequestPayload,
)
from app.modules.organizations.service import OrganizationService


router = APIRouter()


# -------------------------
# PUBLIC APPLICATION
# -------------------------


@router.post("/apply", status_code=status.HTTP_201_CREATED, response_model=OrganizationResponse)
def apply_organization(
    payload: OrganizationApplyRequest,
    db: Session = Depends(get_db),
):
    return OrganizationService(db).apply_organization(payload)


# -------------------------
# SUPERADMIN ENDPOINTS
# -------------------------


@router.post("", status_code=status.HTTP_201_CREATED, response_model=OrganizationResponse)
def create_organization(
    payload: OrganizationCreateRequest,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return OrganizationService(db).create_organization(admin_user, payload)


@router.get("", response_model=PaginatedOrganizationsResponse)
def list_organizations(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status_filter: OrganizationStatus | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, min_length=1, max_length=100),
    _admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return OrganizationService(db).list_organizations(page, page_size, status_filter, search)


@router.patch("/{org_id}/status", response_model=OrganizationResponse)
def update_organization_status(
    org_id: str,
    payload: OrganizationStatusUpdateRequest,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return OrganizationService(db).update_organization_status(admin_user, org_id, payload)


@router.patch("/admin/{org_id}/financial-config", response_model=OrganizationResponse)
def update_organization_financial_config(
    org_id: str,
    payload: OrganizationFinancialConfigRequest,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return OrganizationService(db).update_financial_config(admin_user, org_id, payload)


@router.patch("/admin/earnings/{entry_id}/status", response_model=FinancialLedgerEntryResponse)
def admin_update_ledger_status(
    entry_id: str,
    payload: AdminLedgerStatusUpdateRequest,
    admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    return OrganizationService(db).admin_update_ledger_status(admin_user, entry_id, payload)


@router.get("/{org_id}/details")
def get_organization_details(
    org_id: str,
    _admin_user: User = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
):
    data = OrganizationService(db).get_organization_with_employees(org_id)
    return {
        "organization": OrganizationResponse.model_validate(data["organization"]),
        "employees": [EmployeeResponse.model_validate(e) for e in data["employees"]],
        "total_employees": data["total_employees"],
        "recent_bookings": [BookingResponse.model_validate(b) for b in data["recent_bookings"]],
        "total_bookings": data["total_bookings"],
    }


# -------------------------
# ORGANIZATION PORTAL ENDPOINTS
# -------------------------


@router.get("/me", response_model=OrganizationResponse)
def get_my_organization(
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    return OrganizationService(db).get_my_organization(org_user, require_approved=False)


@router.put("/me", response_model=OrganizationResponse)
def update_my_organization(
    payload: OrganizationProfileUpdateRequest,
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    return OrganizationService(db).update_my_organization(org_user, payload)


@router.get("/me/dashboard")
def get_my_organization_dashboard(
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    data = OrganizationService(db).get_my_dashboard(org_user)
    return {
        "organization": OrganizationResponse.model_validate(data["organization"]),
        "stats": data["stats"],
    }


@router.post("/me/employees", status_code=status.HTTP_201_CREATED, response_model=EmployeeResponse)
def onboard_organization_employee(
    payload: OrganizationEmployeeCreateRequest,
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    return OrganizationService(db).onboard_org_employee(org_user, payload)


@router.get("/me/employees", response_model=PaginatedEmployeesResponse)
def list_organization_employees(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, min_length=1, max_length=100),
    verification_status: str | None = Query(default=None),
    is_available: bool | None = Query(default=None),
    account_status: str | None = Query(default=None),
    designation: str | None = Query(default=None),
    joined_after: date | None = Query(default=None),
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    return OrganizationService(db).list_org_employees(
        org_user,
        page,
        page_size,
        search=search,
        verification_status=verification_status,
        is_available=is_available,
        account_status=account_status,
        designation=designation,
        joined_after=joined_after,
    )


@router.get("/me/employees/{employee_id}")
def get_organization_employee_detail(
    employee_id: str,
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    data = OrganizationService(db).get_org_employee_detail(org_user, employee_id)
    return {
        "employee": EmployeeResponse.model_validate(data["employee"]),
        "performance": data["performance"],
        "earnings_summary": data["earnings_summary"],
        "live_work": data["live_work"],
    }


@router.put("/me/employees/{employee_id}", response_model=EmployeeResponse)
def update_organization_employee(
    employee_id: str,
    payload: OrganizationEmployeeUpdateRequest,
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    return OrganizationService(db).update_org_employee(org_user, employee_id, payload)


@router.patch("/me/employees/{employee_id}/status", response_model=EmployeeResponse)
def update_organization_employee_status(
    employee_id: str,
    payload: OrganizationEmployeeStatusRequest,
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    return OrganizationService(db).update_org_employee_status(org_user, employee_id, payload)


@router.get("/me/employees/{employee_id}/jobs")
def list_organization_employee_jobs(
    employee_id: str,
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    return {"items": OrganizationService(db).list_org_employee_jobs(org_user, employee_id)}


@router.get("/me/employees/{employee_id}/earnings", response_model=list[FinancialLedgerEntryResponse])
def list_organization_employee_earnings(
    employee_id: str,
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    return OrganizationService(db).get_org_earnings(org_user, employee_id=employee_id)


@router.get("/me/employees/{employee_id}/documents", response_model=list[EmployeeDocumentResponse])
def list_organization_employee_documents(
    employee_id: str,
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    return OrganizationService(db).list_org_employee_documents(org_user, employee_id)


@router.post("/me/employees/{employee_id}/documents", status_code=status.HTTP_201_CREATED, response_model=EmployeeDocumentResponse)
async def upload_organization_employee_document(
    employee_id: str,
    document_type: DocumentType = Form(...),
    document_number: str | None = Form(default=None),
    file: UploadFile = File(...),
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    return await OrganizationService(db).upload_org_employee_document(
        org_user, employee_id, document_type, file, document_number
    )


@router.get("/me/available-bookings", response_model=PaginatedBookingsResponse)
def list_available_bookings_for_org(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    return OrganizationService(db).list_open_bookings_for_org(org_user, page, page_size)


@router.get("/me/bookings", response_model=PaginatedBookingsResponse)
def list_organization_bookings(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status_filter: str | None = Query(default=None, alias="status"),
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    return OrganizationService(db).list_org_bookings(org_user, page, page_size, status_filter)


@router.get("/me/bookings/{booking_id}", response_model=BookingResponse)
def get_organization_booking(
    booking_id: str,
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    return OrganizationService(db).get_org_booking(org_user, booking_id)


@router.get("/me/bookings/{booking_id}/eligible-employees", response_model=list[EmployeeResponse])
def list_eligible_employees_for_org_booking(
    booking_id: str,
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    OrganizationService(db).get_org_booking(org_user, booking_id)
    return OrganizationService(db).list_eligible_org_employees(org_user)


@router.post("/me/bookings/{booking_id}/assign", response_model=BookingResponse)
def assign_organization_agent(
    booking_id: str,
    payload: OrganizationBookingAssignRequest,
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    return OrganizationService(db).assign_org_employee_to_booking(org_user, booking_id, payload, allow_reassign=False)


@router.post("/me/bookings/{booking_id}/reassign", response_model=BookingResponse)
def reassign_organization_agent(
    booking_id: str,
    payload: OrganizationBookingAssignRequest,
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    return OrganizationService(db).assign_org_employee_to_booking(org_user, booking_id, payload, allow_reassign=True)


@router.get("/me/assignments")
def list_organization_assignments(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    data = OrganizationService(db).list_org_assignments(org_user, page, page_size)
    return {
        "items": [BookingAssignmentResponse.model_validate(a) for a in data["items"]],
        "total": data["total"],
        "page": data["page"],
        "page_size": data["page_size"],
        "total_pages": data["total_pages"],
    }


@router.get("/me/agent-locations")
def list_organization_agent_locations(
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    return {"items": OrganizationService(db).list_org_agent_locations(org_user)}


@router.get("/me/earnings", response_model=list[FinancialLedgerEntryResponse])
def list_organization_earnings(
    status_filter: str | None = Query(default=None, alias="status"),
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    return OrganizationService(db).get_org_earnings(org_user, status_filter=status_filter)


@router.get("/me/earnings/summary")
def get_organization_earnings_summary(
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    return OrganizationService(db).get_org_earnings_summary(org_user)


@router.get("/me/settlements", response_model=list[FinancialLedgerEntryResponse])
def list_organization_settlements(
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    return OrganizationService(db).get_org_earnings(org_user, status_filter="paid")


@router.post("/me/settlements/request")
def request_organization_settlement(
    payload: SettlementRequestPayload,
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    return OrganizationService(db).request_settlement(org_user, payload)


@router.get("/me/reports")
def get_organization_reports(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    format: str = Query(default="json"),
    org_user: User = Depends(require_organization_admin),
    db: Session = Depends(get_db),
):
    if format.lower() == "csv":
        csv_data = OrganizationService(db).export_org_reports_csv(org_user, start_date=start_date, end_date=end_date)
        return Response(
            content=csv_data,
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="sevya-organization-report.csv"'},
        )
    return OrganizationService(db).get_org_reports(org_user, start_date=start_date, end_date=end_date)
