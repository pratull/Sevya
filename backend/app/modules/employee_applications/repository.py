from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.modules.employee_applications.models import (
    EmployeeApplication,
    EmployeeApplicationDocument,
)


class EmployeeApplicationRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, application_id: str) -> Optional[EmployeeApplication]:
        statement = (
            select(EmployeeApplication)
            .options(joinedload(EmployeeApplication.documents))
            .where(EmployeeApplication.id == application_id)
        )
        return self.db.scalar(statement)

    def get_by_reference(self, reference: str) -> Optional[EmployeeApplication]:
        return self.db.scalar(
            select(EmployeeApplication).where(EmployeeApplication.application_reference == reference)
        )

    def get_active_by_mobile(self, mobile_number: str) -> Optional[EmployeeApplication]:
        return self.db.scalar(
            select(EmployeeApplication).where(
                EmployeeApplication.mobile_number == mobile_number,
                EmployeeApplication.status.in_(
                    ["submitted", "under_review", "shortlisted", "approved", "onboarding_pending", "onboarded"]
                ),
            )
        )

    def create(self, **fields) -> EmployeeApplication:
        app_obj = EmployeeApplication(**fields)
        self.db.add(app_obj)
        self.db.flush()
        return app_obj

    def create_document(self, **fields) -> EmployeeApplicationDocument:
        doc = EmployeeApplicationDocument(**fields)
        self.db.add(doc)
        self.db.flush()
        return doc

    def list_admin(
        self,
        page: int,
        page_size: int,
        status: str | None = None,
        search: str | None = None,
    ) -> tuple[list[EmployeeApplication], int]:
        filters = []
        if status is not None:
            filters.append(EmployeeApplication.status == status)
        if search:
            pattern = f"%{search.strip()}%"
            filters.append(
                or_(
                    EmployeeApplication.full_name.ilike(pattern),
                    EmployeeApplication.mobile_number.ilike(pattern),
                    EmployeeApplication.application_reference.ilike(pattern),
                )
            )

        count_stmt = select(func.count(EmployeeApplication.id))
        data_stmt = select(EmployeeApplication).options(joinedload(EmployeeApplication.documents))
        if filters:
            count_stmt = count_stmt.where(*filters)
            data_stmt = data_stmt.where(*filters)

        total = self.db.scalar(count_stmt) or 0
        items = list(
            self.db.scalars(
                data_stmt.order_by(EmployeeApplication.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).unique().all()
        )
        return items, total

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()
