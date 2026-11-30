import logging
import math
import secrets
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.audit.service import record_audit_log
from app.modules.auth.models import User
from app.modules.employees.models import Employee, EmployeeDocument
from app.modules.employees.repository import EmployeeRepository
from app.modules.employees.schemas import (
    DocumentType,
    EmployeeAdminUpdateRequest,
    EmployeeAvailabilityUpdateRequest,
    EmployeeCreateRequest,
    EmployeeDocumentReviewRequest,
    EmployeeSelfUpdateRequest,
    EmployeeStatusUpdateRequest,
    EmployeeVerificationRequest,
)


logger = logging.getLogger(__name__)


class EmployeeService:
    def __init__(self, db: Session):
        self.db = db
        self.repository = EmployeeRepository(db)

    def _generate_unique_employee_code(self) -> str:
        for _ in range(10):
            code = f"EMP-{secrets.token_hex(3).upper()}"
            if not self.repository.get_by_code(code):
                return code
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to allocate unique employee code",
        )

    def create_employee(self, admin_user: User, payload: EmployeeCreateRequest) -> Employee:
        normalized_email = str(payload.email).strip().lower() if payload.email else None
        existing_user = self.repository.get_user_by_mobile(payload.mobile_number)

        if existing_user:
            if self.repository.get_by_user_id(existing_user.id):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Employee profile already exists for this user",
                )
            if existing_user.role == "admin":
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Admin account cannot be converted into an employee",
                )

        if normalized_email:
            email_owner = self.repository.get_user_by_email(normalized_email)
            if email_owner and (not existing_user or email_owner.id != existing_user.id):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Email address is already in use",
                )

        try:
            if existing_user:
                existing_user.role = "employee"
                existing_user.full_name = payload.full_name
                if normalized_email:
                    existing_user.email = normalized_email
                existing_user.is_active = True
                existing_user.is_verified = True
                existing_user.updated_at = datetime.now(timezone.utc)
                user = existing_user
            else:
                user = self.repository.create_user_for_employee(
                    mobile_number=payload.mobile_number,
                    full_name=payload.full_name,
                    email=normalized_email,
                )

            employee = self.repository.create_employee(
                user_id=user.id,
                employee_code=self._generate_unique_employee_code(),
                designation=payload.designation,
                date_of_joining=payload.date_of_joining,
                employment_type=payload.employment_type,
                emergency_contact_name=payload.emergency_contact_name,
                emergency_contact_number=payload.emergency_contact_number,
                address=payload.address,
                city=payload.city,
                state=payload.state,
                pincode=payload.pincode,
                verification_status="pending",
                is_available=False,
            )
            self.repository.commit()
            employee_loaded = self.repository.get_by_id(employee.id)
            logger.info(
                "AUDIT employee_onboarded admin_id=%s employee_id=%s user_id=%s",
                admin_user.id,
                employee.id,
                user.id,
            )
            return employee_loaded  # type: ignore[return-value]
        except IntegrityError:
            self.repository.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Employee creation conflicts with an existing record",
            )

    def list_employees(
        self,
        page: int,
        page_size: int,
        search: str | None = None,
        verification_status: str | None = None,
        is_active: bool | None = None,
        is_available: bool | None = None,
    ) -> dict:
        items, total = self.repository.list_employees(
            page=page,
            page_size=page_size,
            search=search,
            verification_status=verification_status,
            is_active=is_active,
            is_available=is_available,
        )
        total_pages = math.ceil(total / page_size) if total > 0 else 0
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        }

    def get_employee_by_id(self, employee_id: str) -> Employee:
        employee = self.repository.get_by_id(employee_id)
        if not employee:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Employee not found",
            )
        return employee

    def admin_update_employee(
        self,
        employee_id: str,
        payload: EmployeeAdminUpdateRequest,
    ) -> Employee:
        employee = self.get_employee_by_id(employee_id)
        updates = payload.model_dump(exclude_unset=True)
        self.repository.update_employee(employee, updates)
        self.repository.commit()
        return self.get_employee_by_id(employee_id)

    def verify_employee(
        self,
        admin_user: User,
        employee_id: str,
        payload: EmployeeVerificationRequest,
    ) -> Employee:
        employee = self.get_employee_by_id(employee_id)
        self.repository.update_employee(
            employee,
            {
                "verification_status": payload.verification_status,
                "verification_remarks": payload.verification_remarks,
            },
        )
        self.repository.commit()
        logger.info(
            "AUDIT employee_verification admin_id=%s employee_id=%s status=%s",
            admin_user.id,
            employee.id,
            payload.verification_status,
        )
        return self.get_employee_by_id(employee_id)

    def update_employee_status(
        self,
        admin_user: User,
        employee_id: str,
        payload: EmployeeStatusUpdateRequest,
    ) -> Employee:
        employee = self.get_employee_by_id(employee_id)
        if employee.user_id == admin_user.id and not payload.is_active:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Admins cannot deactivate their own account",
            )
        if employee.user.is_active == payload.is_active:
            state_label = "active" if payload.is_active else "inactive"
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Employee account is already {state_label}",
            )

        employee.user.is_active = payload.is_active
        employee.user.updated_at = datetime.now(timezone.utc)
        employee.updated_at = datetime.now(timezone.utc)
        self.repository.commit()

        logger.info(
            "AUDIT employee_status_change admin_id=%s employee_id=%s is_active=%s reason=%s",
            admin_user.id,
            employee.id,
            payload.is_active,
            payload.reason,
        )
        return self.get_employee_by_id(employee_id)

    def get_my_employee_profile(self, current_user: User) -> Employee:
        employee = self.repository.get_by_user_id(current_user.id)
        if not employee:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Employee profile not found",
            )
        return employee

    def update_my_employee_profile(
        self,
        current_user: User,
        payload: EmployeeSelfUpdateRequest,
    ) -> Employee:
        employee = self.get_my_employee_profile(current_user)
        updates = payload.model_dump(exclude_unset=True)
        self.repository.update_employee(employee, updates)
        self.repository.commit()
        return self.get_my_employee_profile(current_user)

    async def upload_my_document(
        self,
        current_user: User,
        document_type: DocumentType,
        document_number: str | None,
        file: UploadFile,
    ) -> EmployeeDocument:
        from app.modules.storage.service import StorageApplicationService

        employee = self.get_my_employee_profile(current_user)
        storage_app = StorageApplicationService(self.db)
        file_obj = await storage_app.store_validated_object(
            owner_user_id=current_user.id,
            entity_type="employee",
            entity_id=employee.id,
            document_type=document_type,
            file=file,
        )

        cleaned_number = document_number.strip() if document_number else None
        try:
            doc = self.repository.create_document(
                employee_id=employee.id,
                document_type=document_type,
                document_number=cleaned_number or None,
                file_path=file_obj.object_key,
                file_object_id=file_obj.id,
            )
            self.repository.commit()
            self.repository.refresh(doc)
            return doc
        except Exception:
            self.repository.rollback()
            try:
                storage_app.storage.delete_object(file_obj.object_key, file_obj.bucket_name)
            except Exception:
                pass
            raise

    def list_my_documents(self, current_user: User) -> list[EmployeeDocument]:
        employee = self.get_my_employee_profile(current_user)
        return self.repository.list_documents_for_employee(employee.id)

    def list_employee_documents_for_admin(self, employee_id: str) -> list[EmployeeDocument]:
        employee = self.get_employee_by_id(employee_id)
        return self.repository.list_documents_for_employee(employee.id)

    def update_my_availability(
        self,
        current_user: User,
        payload: EmployeeAvailabilityUpdateRequest,
    ) -> Employee:
        employee = self.get_my_employee_profile(current_user)
        if payload.is_available and employee.verification_status != "approved":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only verification-approved employees can become available",
            )
        self.repository.update_employee(employee, {"is_available": payload.is_available})
        record_audit_log(
            self.db,
            actor_user_id=current_user.id,
            action="employee_availability_updated",
            entity_type="employee",
            entity_id=employee.id,
            metadata={"is_available": payload.is_available},
        )
        self.repository.commit()
        return self.get_my_employee_profile(current_user)

    def review_employee_document(
        self,
        admin_user: User,
        employee_id: str,
        document_id: str,
        payload: EmployeeDocumentReviewRequest,
    ) -> EmployeeDocument:
        employee = self.get_employee_by_id(employee_id)
        doc = self.db.get(EmployeeDocument, document_id)
        if not doc or doc.employee_id != employee.id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

        doc.verification_status = payload.verification_status
        doc.admin_remarks = payload.admin_remarks
        doc.reviewed_at = datetime.now(timezone.utc)
        record_audit_log(
            self.db,
            actor_user_id=admin_user.id,
            action="employee_document_reviewed",
            entity_type="employee_document",
            entity_id=doc.id,
            metadata={"employee_id": employee.id, "status": payload.verification_status},
        )
        self.repository.commit()
        self.db.refresh(doc)
        return doc
