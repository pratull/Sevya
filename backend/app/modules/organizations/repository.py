from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.modules.auth.models import User
from app.modules.bookings.models import Booking, BookingAssignment
from app.modules.employees.models import Employee, EmployeeDocument
from app.modules.location.models import EmployeeLocation
from app.modules.organizations.models import (
    FinancialLedgerEntry,
    Organization,
    OrganizationMembership,
)


class OrganizationRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, org_id: str) -> Optional[Organization]:
        return self.db.get(Organization, org_id)

    def get_by_code(self, code: str) -> Optional[Organization]:
        return self.db.scalar(select(Organization).where(Organization.organization_code == code))

    def get_by_owner_user_id(self, user_id: str) -> Optional[Organization]:
        org = self.db.scalar(select(Organization).where(Organization.owner_user_id == user_id))
        if org:
            return org
        membership = self.db.scalar(
            select(OrganizationMembership).where(
                OrganizationMembership.user_id == user_id,
                OrganizationMembership.membership_role == "organization_admin",
                OrganizationMembership.status == "active",
            )
        )
        return self.get_by_id(membership.organization_id) if membership else None

    def get_by_mobile(self, mobile: str) -> Optional[Organization]:
        return self.db.scalar(select(Organization).where(Organization.contact_mobile == mobile))

    def get_user_by_mobile(self, mobile: str) -> Optional[User]:
        return self.db.scalar(select(User).where(User.mobile_number == mobile))

    def create(self, **fields) -> Organization:
        org = Organization(**fields)
        self.db.add(org)
        self.db.flush()
        return org

    def ensure_membership(self, org_id: str, user_id: str, membership_role: str = "employee") -> OrganizationMembership:
        existing = self.db.scalar(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.user_id == user_id,
            )
        )
        if existing:
            existing.membership_role = membership_role
            existing.status = "active"
            self.db.flush()
            return existing
        mem = OrganizationMembership(
            organization_id=org_id,
            user_id=user_id,
            membership_role=membership_role,
            status="active",
        )
        self.db.add(mem)
        self.db.flush()
        return mem

    def list_admin(
        self,
        page: int,
        page_size: int,
        status_filter: str | None = None,
        search: str | None = None,
    ) -> tuple[list[Organization], int]:
        filters = []
        if status_filter:
            filters.append(Organization.status == status_filter)
        if search:
            pat = f"%{search.strip()}%"
            filters.append(
                or_(
                    Organization.name.ilike(pat),
                    Organization.organization_code.ilike(pat),
                    Organization.contact_mobile.ilike(pat),
                    Organization.city.ilike(pat),
                )
            )
        total = self.db.scalar(select(func.count(Organization.id)).where(*filters)) or 0
        items = list(
            self.db.scalars(
                select(Organization)
                .where(*filters)
                .order_by(Organization.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
        )
        return items, total

    def list_org_employees(
        self,
        org_id: str,
        page: int,
        page_size: int,
        search: str | None = None,
        verification_status: str | None = None,
        is_available: bool | None = None,
        account_status: str | None = None,
        designation: str | None = None,
        joined_after: date | None = None,
    ) -> tuple[list[Employee], int]:
        filters = [Employee.organization_id == org_id]
        if verification_status:
            filters.append(Employee.verification_status == verification_status)
        if is_available is not None:
            filters.append(Employee.is_available.is_(is_available))
        if account_status:
            filters.append(Employee.account_status == account_status)
        if designation:
            filters.append(Employee.designation.ilike(f"%{designation.strip()}%"))
        if joined_after:
            filters.append(Employee.date_of_joining >= joined_after)
        if search:
            pat = f"%{search.strip()}%"
            filters.append(
                or_(
                    Employee.employee_code.ilike(pat),
                    User.full_name.ilike(pat),
                    User.mobile_number.ilike(pat),
                    User.email.ilike(pat),
                )
            )

        count_stmt = select(func.count(Employee.id)).join(Employee.user).where(*filters)
        total = self.db.scalar(count_stmt) or 0
        items = list(
            self.db.scalars(
                select(Employee)
                .join(Employee.user)
                .options(joinedload(Employee.user))
                .where(*filters)
                .order_by(Employee.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
        )
        return items, total

    def get_org_employee(self, org_id: str, employee_id: str) -> Optional[Employee]:
        return self.db.scalar(
            select(Employee)
            .options(joinedload(Employee.user), joinedload(Employee.documents))
            .where(Employee.id == employee_id, Employee.organization_id == org_id)
        )

    def list_eligible_org_employees(self, org_id: str) -> list[Employee]:
        return list(
            self.db.scalars(
                select(Employee)
                .join(Employee.user)
                .options(joinedload(Employee.user))
                .where(
                    Employee.organization_id == org_id,
                    User.is_active.is_(True),
                    Employee.account_status == "active",
                    Employee.verification_status == "approved",
                    Employee.is_available.is_(True),
                )
                .order_by(Employee.created_at.desc())
            ).all()
        )

    def list_org_bookings(
        self,
        org_id: str,
        page: int,
        page_size: int,
        status_filter: str | None = None,
    ) -> tuple[list[Booking], int]:
        filters = [Booking.organization_id == org_id]
        if status_filter:
            filters.append(Booking.status == status_filter)
        total = self.db.scalar(select(func.count(Booking.id)).where(*filters)) or 0
        items = list(
            self.db.scalars(
                select(Booking)
                .options(
                    joinedload(Booking.assignments)
                    .joinedload(BookingAssignment.employee)
                    .joinedload(Employee.user)
                )
                .where(*filters)
                .order_by(Booking.scheduled_date.asc(), Booking.scheduled_start_time.asc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
            .unique()
            .all()
        )
        return items, total

    def list_org_assignments(self, org_id: str, page: int, page_size: int) -> tuple[list[BookingAssignment], int]:
        filters = [Employee.organization_id == org_id]
        total = (
            self.db.scalar(
                select(func.count(BookingAssignment.id))
                .join(BookingAssignment.employee)
                .where(*filters)
            )
            or 0
        )
        items = list(
            self.db.scalars(
                select(BookingAssignment)
                .join(BookingAssignment.employee)
                .options(joinedload(BookingAssignment.employee))
                .where(*filters)
                .order_by(BookingAssignment.assigned_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
        )
        return items, total

    def list_employee_jobs(self, employee_id: str) -> list[BookingAssignment]:
        return list(
            self.db.scalars(
                select(BookingAssignment)
                .options(joinedload(BookingAssignment.booking))
                .where(BookingAssignment.employee_id == employee_id)
                .order_by(BookingAssignment.assigned_at.desc())
            ).all()
        )

    def list_employee_documents(self, employee_id: str) -> list[EmployeeDocument]:
        return list(
            self.db.scalars(
                select(EmployeeDocument)
                .where(EmployeeDocument.employee_id == employee_id)
                .order_by(EmployeeDocument.uploaded_at.desc())
            ).all()
        )

    def list_active_org_locations(self, org_id: str) -> list[tuple[Booking, EmployeeLocation | None]]:
        bookings = list(
            self.db.scalars(
                select(Booking)
                .options(
                    joinedload(Booking.assignments)
                    .joinedload(BookingAssignment.employee)
                    .joinedload(Employee.user)
                )
                .where(
                    Booking.organization_id == org_id,
                    Booking.status.in_(["assigned", "accepted", "in_progress"]),
                )
                .order_by(Booking.scheduled_date.asc())
            )
            .unique()
            .all()
        )
        return [(b, self.db.scalar(select(EmployeeLocation).where(EmployeeLocation.booking_id == b.id))) for b in bookings]

    def list_ledger_entries(
        self,
        org_id: str,
        employee_id: str | None = None,
        status_filter: str | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> list[FinancialLedgerEntry]:
        filters = [FinancialLedgerEntry.organization_id == org_id]
        if employee_id:
            filters.append(FinancialLedgerEntry.employee_id == employee_id)
        if status_filter:
            filters.append(FinancialLedgerEntry.status == status_filter)
        if start_date:
            filters.append(FinancialLedgerEntry.created_at >= datetime.combine(start_date, datetime.min.time(), tzinfo=timezone.utc))
        if end_date:
            filters.append(FinancialLedgerEntry.created_at <= datetime.combine(end_date, datetime.max.time(), tzinfo=timezone.utc))
        return list(
            self.db.scalars(
                select(FinancialLedgerEntry).where(*filters).order_by(FinancialLedgerEntry.created_at.desc())
            ).all()
        )

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()
