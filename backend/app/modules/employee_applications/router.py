from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin
from app.modules.auth.models import User
from app.modules.employee_applications.schemas import (
    AppDocumentType,
    ApplicationDocumentResponse,
    ApplicationStatus,
    EmployeeApplicationCreateRequest,
    EmployeeApplicationInterviewRequest,
    EmployeeApplicationOnboardRequest,
    EmployeeApplicationResponse,
    EmployeeApplicationStatusUpdateRequest,
    PaginatedApplicationsResponse,
)
from app.modules.employee_applications.service import EmployeeApplicationService


router = APIRouter()


@router.post("", status_code=status.HTTP_201_CREATED, response_model=EmployeeApplicationResponse)
def submit_application(
    payload: EmployeeApplicationCreateRequest,
    db: Session = Depends(get_db),
):
    return EmployeeApplicationService(db).submit_application(payload)


@router.post(
    "/{application_id}/documents",
    status_code=status.HTTP_201_CREATED,
    response_model=ApplicationDocumentResponse,
)
async def upload_application_document(
    application_id: str,
    document_type: AppDocumentType = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    return await EmployeeApplicationService(db).upload_application_document(
        application_id=application_id,
        document_type=document_type,
        file=file,
    )


@router.get("/admin", response_model=PaginatedApplicationsResponse)
def list_applications(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status_filter: ApplicationStatus | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, min_length=1, max_length=100),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return EmployeeApplicationService(db).list_applications(
        page=page,
        page_size=page_size,
        status_filter=status_filter,
        search=search,
    )


@router.get("/admin/{application_id}", response_model=EmployeeApplicationResponse)
def get_application(
    application_id: str,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return EmployeeApplicationService(db).get_application(application_id)


@router.patch("/admin/{application_id}/status", response_model=EmployeeApplicationResponse)
def update_application_status(
    application_id: str,
    payload: EmployeeApplicationStatusUpdateRequest,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return EmployeeApplicationService(db).update_status(admin_user, application_id, payload)


@router.patch("/admin/{application_id}/interview", response_model=EmployeeApplicationResponse)
def conduct_application_interview(
    application_id: str,
    payload: EmployeeApplicationInterviewRequest,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return EmployeeApplicationService(db).conduct_interview(admin_user, application_id, payload)


@router.post("/admin/{application_id}/onboard", response_model=EmployeeApplicationResponse)
def onboard_application(
    application_id: str,
    payload: EmployeeApplicationOnboardRequest = EmployeeApplicationOnboardRequest(),
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return EmployeeApplicationService(db).onboard_application(admin_user, application_id, payload)
