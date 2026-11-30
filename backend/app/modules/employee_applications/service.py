import math
import secrets
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.auth.models import User
from app.modules.audit.service import record_audit_log
from app.modules.employee_applications.models import (
    EmployeeApplication,
    EmployeeApplicationDocument,
)
from app.modules.employee_applications.repository import EmployeeApplicationRepository
from app.modules.employee_applications.schemas import (
    AppDocumentType,
    EmployeeApplicationCreateRequest,
    EmployeeApplicationInterviewRequest,
    EmployeeApplicationOnboardRequest,
    EmployeeApplicationStatusUpdateRequest,
)
from app.modules.employees.repository import EmployeeRepository


ALLOWED_STATUS_TRANSITIONS: dict[str, set[str]] = {
    "submitted": {"under_review", "shortlisted", "interview_scheduled", "rejected"},
    "under_review": {"shortlisted", "interview_scheduled", "rejected"},
    "shortlisted": {"interview_scheduled", "rejected"},
    "interview_scheduled": {"interview_passed", "rejected"},
    "interview_passed": {"approved", "rejected"},
    "approved": {"onboarding_pending", "rejected"},
    "onboarding_pending": {"rejected"},
    "rejected": set(),
    "onboarded": set(),
}


class EmployeeApplicationService:
    def __init__(self, db: Session):
        self.db = db
        self.repository = EmployeeApplicationRepository(db)

    def _generate_reference(self) -> str:
        for _ in range(10):
            ref = f"APP-{secrets.token_hex(4).upper()}"
            if not self.repository.get_by_reference(ref):
                return ref
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to allocate application reference",
        )

    def submit_application(self, payload: EmployeeApplicationCreateRequest) -> EmployeeApplication:
        if self.repository.get_active_by_mobile(payload.mobile_number):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An active application or employee record already exists for this mobile number",
            )

        app_obj = self.repository.create(
            application_reference=self._generate_reference(),
            status="submitted",
            **payload.model_dump(),
        )
        self.repository.commit()
        return self.repository.get_by_id(app_obj.id)  # type: ignore[return-value]

    async def upload_application_document(
        self,
        application_id: str,
        document_type: AppDocumentType,
        file: UploadFile,
    ) -> EmployeeApplicationDocument:
        from app.modules.storage.service import StorageApplicationService

        app_obj = self.repository.get_by_id(application_id)
        if not app_obj:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Application not found")
        if app_obj.status in {"rejected", "onboarded"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot upload documents for a {app_obj.status} application",
            )

        storage_app = StorageApplicationService(self.db)
        file_obj = await storage_app.store_validated_object(
            owner_user_id=None,
            entity_type="employee_application",
            entity_id=app_obj.id,
            document_type=document_type,
            file=file,
        )

        try:
            doc = self.repository.create_document(
                application_id=app_obj.id,
                document_type=document_type,
                file_path=file_obj.object_key,
                file_object_id=file_obj.id,
                original_filename=file_obj.original_filename,
                verification_status="pending",
            )
            self.repository.commit()
            self.db.refresh(doc)
            return doc
        except Exception:
            self.repository.rollback()
            try:
                storage_app.storage.delete_object(file_obj.object_key, file_obj.bucket_name)
            except Exception:
                pass
            raise

    def list_applications(
        self,
        page: int,
        page_size: int,
        status_filter: str | None = None,
        search: str | None = None,
    ) -> dict:
        items, total = self.repository.list_admin(page, page_size, status_filter, search)
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": math.ceil(total / page_size) if total > 0 else 0,
        }

    def get_application(self, application_id: str) -> EmployeeApplication:
        app_obj = self.repository.get_by_id(application_id)
        if not app_obj:
            raise HTTPException(status_code=404, detail="Application not found")
        return app_obj

    def update_status(
        self,
        admin_user: User,
        application_id: str,
        payload: EmployeeApplicationStatusUpdateRequest,
    ) -> EmployeeApplication:
        app_obj = self.get_application(application_id)
        allowed = ALLOWED_STATUS_TRANSITIONS.get(app_obj.status, set())
        if payload.status not in allowed:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid application transition from '{app_obj.status}' to '{payload.status}'",
            )
        if payload.status == "approved" and app_obj.interview_status != "passed":
            raise HTTPException(
                status_code=400,
                detail="Applicant must pass the strict interview before approval",
            )

        app_obj.status = payload.status
        app_obj.admin_remarks = payload.admin_remarks
        app_obj.reviewed_by = admin_user.id
        app_obj.reviewed_at = datetime.now(timezone.utc)
        app_obj.updated_at = datetime.now(timezone.utc)

        record_audit_log(
            self.db,
            actor_user_id=admin_user.id,
            action="employee_application_status_updated",
            entity_type="employee_application",
            entity_id=app_obj.id,
            metadata={"new_status": payload.status},
        )
        self.repository.commit()
        return self.get_application(app_obj.id)

    def conduct_interview(
        self,
        admin_user: User,
        application_id: str,
        payload: EmployeeApplicationInterviewRequest,
    ) -> EmployeeApplication:
        app_obj = self.get_application(application_id)
        now = datetime.now(timezone.utc)

        if payload.action == "schedule":
            if app_obj.status not in {"submitted", "under_review", "shortlisted", "interview_scheduled"}:
                raise HTTPException(
                    status_code=400,
                    detail=f"Cannot schedule interview from status '{app_obj.status}'",
                )
            app_obj.status = "interview_scheduled"
            app_obj.interview_status = "scheduled"
            app_obj.interview_scheduled_at = payload.interview_scheduled_at
            app_obj.interview_notes = payload.interview_notes
        elif payload.action == "pass":
            if app_obj.status != "interview_scheduled":
                raise HTTPException(
                    status_code=400,
                    detail="Interview must be scheduled before recording a pass result",
                )
            app_obj.status = "interview_passed"
            app_obj.interview_status = "passed"
            app_obj.interview_score = payload.interview_score
            app_obj.interview_notes = payload.interview_notes
            app_obj.interviewed_by = admin_user.id
        elif payload.action == "fail":
            if app_obj.status != "interview_scheduled":
                raise HTTPException(
                    status_code=400,
                    detail="Interview must be scheduled before recording a fail result",
                )
            app_obj.status = "rejected"
            app_obj.interview_status = "failed"
            app_obj.interview_score = payload.interview_score
            app_obj.interview_notes = payload.interview_notes
            app_obj.admin_remarks = payload.interview_notes
            app_obj.interviewed_by = admin_user.id

        app_obj.reviewed_by = admin_user.id
        app_obj.reviewed_at = now
        app_obj.updated_at = now

        record_audit_log(
            self.db,
            actor_user_id=admin_user.id,
            action="employee_application_interview_updated",
            entity_type="employee_application",
            entity_id=app_obj.id,
            metadata={
                "action": payload.action,
                "interview_status": app_obj.interview_status,
                "interview_score": app_obj.interview_score,
            },
        )
        self.repository.commit()
        return self.get_application(app_obj.id)

    def onboard_application(
        self,
        admin_user: User,
        application_id: str,
        payload: EmployeeApplicationOnboardRequest,
    ) -> EmployeeApplication:
        app_obj = self.get_application(application_id)
        if app_obj.status == "onboarded" or app_obj.onboarded_employee_id:
            raise HTTPException(status_code=409, detail="Application has already been onboarded")
        if app_obj.status not in {"approved", "onboarding_pending"}:
            raise HTTPException(
                status_code=400,
                detail="Application must be approved before onboarding",
            )

        emp_repo = EmployeeRepository(self.db)
        existing_user = emp_repo.get_user_by_mobile(app_obj.mobile_number)
        if existing_user:
            if emp_repo.get_by_user_id(existing_user.id):
                raise HTTPException(status_code=409, detail="Employee profile already exists for this user")
            if existing_user.role == "admin":
                raise HTTPException(status_code=400, detail="Admin account cannot be converted to employee")

        normalized_email = app_obj.email.strip().lower() if app_obj.email else None
        if normalized_email:
            email_owner = emp_repo.get_user_by_email(normalized_email)
            if email_owner and (not existing_user or email_owner.id != existing_user.id):
                raise HTTPException(status_code=409, detail="Email address is already in use")

        try:
            if existing_user:
                existing_user.role = "employee"
                existing_user.full_name = app_obj.full_name
                if normalized_email:
                    existing_user.email = normalized_email
                existing_user.is_active = True
                existing_user.is_verified = True
                existing_user.updated_at = datetime.now(timezone.utc)
                user = existing_user
            else:
                user = emp_repo.create_user_for_employee(
                    mobile_number=app_obj.mobile_number,
                    full_name=app_obj.full_name,
                    email=normalized_email,
                )

            code = f"EMP-{secrets.token_hex(3).upper()}"
            while emp_repo.get_by_code(code):
                code = f"EMP-{secrets.token_hex(3).upper()}"

            employee = emp_repo.create_employee(
                user_id=user.id,
                employee_code=code,
                designation=payload.designation or app_obj.preferred_designation,
                date_of_joining=payload.date_of_joining or date.today(),
                employment_type=app_obj.employment_type,
                emergency_contact_name=app_obj.emergency_contact_name,
                emergency_contact_number=app_obj.emergency_contact_number,
                address=app_obj.address,
                city=app_obj.city,
                state=app_obj.state,
                pincode=app_obj.pincode,
                verification_status="pending",
                is_available=False,
            )

            app_obj.status = "onboarded"
            app_obj.onboarded_employee_id = employee.id
            app_obj.reviewed_by = admin_user.id
            app_obj.reviewed_at = datetime.now(timezone.utc)
            app_obj.updated_at = datetime.now(timezone.utc)

            record_audit_log(
                self.db,
                actor_user_id=admin_user.id,
                action="employee_onboarded_from_application",
                entity_type="employee_application",
                entity_id=app_obj.id,
                metadata={"employee_id": employee.id, "employee_code": employee.employee_code},
            )
            self.repository.commit()
            return self.get_application(app_obj.id)
        except IntegrityError:
            self.repository.rollback()
            raise HTTPException(status_code=409, detail="Onboarding conflicts with an existing record")
