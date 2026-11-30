from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.modules.auth.models import User
from app.modules.employees.models import Employee, EmployeeDocument


class EmployeeRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_user_by_mobile(self, mobile_number: str) -> Optional[User]:
        return self.db.scalar(select(User).where(User.mobile_number == mobile_number))

    def get_user_by_email(self, email: str) -> Optional[User]:
        return self.db.scalar(select(User).where(func.lower(User.email) == email.lower()))

    def get_by_id(self, employee_id: str) -> Optional[Employee]:
        statement = (
            select(Employee)
            .options(joinedload(Employee.user))
            .where(Employee.id == employee_id)
        )
        return self.db.scalar(statement)

    def get_by_user_id(self, user_id: str) -> Optional[Employee]:
        statement = (
            select(Employee)
            .options(joinedload(Employee.user))
            .where(Employee.user_id == user_id)
        )
        return self.db.scalar(statement)

    def get_by_code(self, employee_code: str) -> Optional[Employee]:
        return self.db.scalar(
            select(Employee).where(Employee.employee_code == employee_code)
        )

    def create_user_for_employee(
        self,
        mobile_number: str,
        full_name: str,
        email: str | None,
    ) -> User:
        user = User(
            mobile_number=mobile_number,
            full_name=full_name,
            email=email,
            role="employee",
            is_active=True,
            is_verified=True,
        )
        self.db.add(user)
        self.db.flush()
        return user

    def create_employee(self, **fields) -> Employee:
        employee = Employee(**fields)
        self.db.add(employee)
        self.db.flush()
        return employee

    def update_employee(self, employee: Employee, updates: dict) -> Employee:
        for field, value in updates.items():
            setattr(employee, field, value)
        employee.updated_at = datetime.now(timezone.utc)
        self.db.flush()
        return employee

    def list_employees(
        self,
        page: int,
        page_size: int,
        search: str | None = None,
        verification_status: str | None = None,
        is_active: bool | None = None,
        is_available: bool | None = None,
    ) -> tuple[list[Employee], int]:
        filters = []
        if verification_status is not None:
            filters.append(Employee.verification_status == verification_status)
        if is_active is not None:
            filters.append(User.is_active.is_(is_active))
        if is_available is not None:
            filters.append(Employee.is_available.is_(is_available))
        if search:
            pattern = f"%{search.strip()}%"
            filters.append(
                or_(
                    User.full_name.ilike(pattern),
                    User.mobile_number.ilike(pattern),
                    Employee.employee_code.ilike(pattern),
                )
            )

        count_stmt = select(func.count(Employee.id)).join(Employee.user)
        data_stmt = (
            select(Employee)
            .join(Employee.user)
            .options(joinedload(Employee.user))
        )
        if filters:
            count_stmt = count_stmt.where(*filters)
            data_stmt = data_stmt.where(*filters)

        total = self.db.scalar(count_stmt) or 0
        items = list(
            self.db.scalars(
                data_stmt.order_by(Employee.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
        )
        return items, total

    def create_document(
        self,
        employee_id: str,
        document_type: str,
        document_number: str | None,
        file_path: str,
        file_object_id: str | None = None,
    ) -> EmployeeDocument:
        doc = EmployeeDocument(
            employee_id=employee_id,
            document_type=document_type,
            document_number=document_number,
            file_path=file_path,
            file_object_id=file_object_id,
            verification_status="pending",
        )
        self.db.add(doc)
        self.db.flush()
        return doc

    def list_documents_for_employee(self, employee_id: str) -> list[EmployeeDocument]:
        statement = (
            select(EmployeeDocument)
            .where(EmployeeDocument.employee_id == employee_id)
            .order_by(EmployeeDocument.uploaded_at.desc())
        )
        return list(self.db.scalars(statement).all())

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()

    def refresh(self, instance) -> None:
        self.db.refresh(instance)
