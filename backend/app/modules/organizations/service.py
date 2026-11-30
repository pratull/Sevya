import csv
import io
import math
import secrets
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.audit.service import record_audit_log
from app.modules.auth.models import User
from app.modules.bookings.models import Booking, BookingAssignment
from app.modules.bookings.repository import BookingRepository
from app.modules.employees.models import Employee, EmployeeDocument
from app.modules.employees.repository import EmployeeRepository
from app.modules.employees.schemas import DocumentType
from app.modules.location.models import EmployeeLocation
from app.modules.notifications.service import NotificationService
from app.modules.organizations.models import FinancialLedgerEntry, Organization
from app.modules.organizations.repository import OrganizationRepository
from app.modules.organizations.schemas import (
    AdminLedgerStatusUpdateRequest,
    OrganizationApplyRequest,
    OrganizationBookingAssignRequest,
    OrganizationCreateRequest,
    OrganizationEmployeeCreateRequest,
    OrganizationEmployeeStatusRequest,
    OrganizationEmployeeUpdateRequest,
    OrganizationFinancialConfigRequest,
    OrganizationProfileUpdateRequest,
    OrganizationStatusUpdateRequest,
    SettlementRequestPayload,
)


def _money(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class OrganizationService:
    def __init__(self, db: Session):
        self.db = db
        self.repository = OrganizationRepository(db)

    def _generate_org_code(self) -> str:
        for _ in range(10):
            code = f"ORG-{secrets.token_hex(3).upper()}"
            if not self.repository.get_by_code(code):
                return code
        raise HTTPException(status_code=500, detail="Unable to allocate organization code")

    def _provision_org(
        self,
        payload: OrganizationCreateRequest,
        initial_status: str,
        is_active: bool,
        actor_user: User | None,
        terms_accepted: bool = True,
    ) -> Organization:
        if self.repository.get_by_mobile(payload.contact_mobile):
            raise HTTPException(status_code=409, detail="Organization with this contact mobile already exists")

        existing_user = self.repository.get_user_by_mobile(payload.contact_mobile)
        if existing_user:
            if existing_user.role in {"admin", "employee"}:
                raise HTTPException(
                    status_code=400,
                    detail=f"Mobile number already belongs to a '{existing_user.role}' account",
                )
            if self.repository.get_by_owner_user_id(existing_user.id):
                raise HTTPException(status_code=409, detail="User already owns an organization")
            existing_user.role = "organization_admin"
            existing_user.full_name = payload.contact_person.strip()
            if payload.contact_email:
                existing_user.email = str(payload.contact_email).strip().lower()
            existing_user.is_active = True
            existing_user.is_verified = True
            owner = existing_user
        else:
            owner = User(
                mobile_number=payload.contact_mobile,
                full_name=payload.contact_person.strip(),
                email=str(payload.contact_email).strip().lower() if payload.contact_email else None,
                role="organization_admin",
                is_active=True,
                is_verified=True,
                profile_completed=True,
            )
            self.db.add(owner)
            self.db.flush()

        now = datetime.now(timezone.utc)
        org = self.repository.create(
            organization_code=self._generate_org_code(),
            name=payload.name.strip(),
            organization_type=payload.organization_type.strip(),
            license_number=payload.license_number.strip() if payload.license_number else None,
            registration_number=payload.registration_number.strip() if payload.registration_number else None,
            tax_id=payload.tax_id.strip() if payload.tax_id else None,
            contact_person=payload.contact_person.strip(),
            contact_mobile=payload.contact_mobile,
            contact_email=str(payload.contact_email).strip().lower() if payload.contact_email else None,
            address=payload.address.strip() if payload.address else None,
            city=payload.city.strip() if payload.city else None,
            state=payload.state.strip() if payload.state else None,
            pincode=payload.pincode,
            description=payload.description.strip() if payload.description else None,
            terms_accepted=terms_accepted,
            service_categories=payload.service_categories,
            status=initial_status,
            is_active=is_active,
            owner_user_id=owner.id,
            created_by=actor_user.id if actor_user else owner.id,
            approved_by=actor_user.id if (actor_user and initial_status == "approved") else None,
            approved_at=now if initial_status == "approved" else None,
        )
        self.repository.ensure_membership(org.id, owner.id, membership_role="organization_admin")
        record_audit_log(
            self.db,
            actor_user_id=actor_user.id if actor_user else owner.id,
            action="organization_created" if initial_status == "approved" else "organization_applied",
            entity_type="organization",
            entity_id=org.id,
            metadata={"organization_code": org.organization_code, "status": initial_status},
        )
        self.repository.commit()
        self.db.refresh(org)
        return org

    # -------------------------
    # PUBLIC & SUPERADMIN OPERATIONS
    # -------------------------

    def apply_organization(self, payload: OrganizationApplyRequest) -> Organization:
        return self._provision_org(
            payload=payload,
            initial_status="submitted",
            is_active=False,
            actor_user=None,
            terms_accepted=payload.terms_accepted,
        )

    def create_organization(self, admin_user: User, payload: OrganizationCreateRequest) -> Organization:
        return self._provision_org(
            payload=payload,
            initial_status="approved",
            is_active=True,
            actor_user=admin_user,
            terms_accepted=True,
        )

    def list_organizations(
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

    def update_organization_status(
        self,
        admin_user: User,
        org_id: str,
        payload: OrganizationStatusUpdateRequest,
    ) -> Organization:
        org = self.repository.get_by_id(org_id)
        if not org:
            raise HTTPException(status_code=404, detail="Organization not found")
        now = datetime.now(timezone.utc)
        org.status = payload.status
        if payload.is_active is not None:
            org.is_active = payload.is_active
        elif payload.status == "approved":
            org.is_active = True
        elif payload.status in {"suspended", "rejected"}:
            org.is_active = False

        if payload.status == "approved":
            org.approved_by = admin_user.id
            org.approved_at = now
        if payload.admin_remarks is not None:
            org.admin_remarks = payload.admin_remarks.strip() or None
        org.updated_at = now

        record_audit_log(
            self.db,
            actor_user_id=admin_user.id,
            action="organization_status_updated",
            entity_type="organization",
            entity_id=org.id,
            metadata={"status": org.status, "is_active": org.is_active},
        )
        self.repository.commit()
        self.db.refresh(org)
        return org

    def update_financial_config(
        self,
        admin_user: User,
        org_id: str,
        payload: OrganizationFinancialConfigRequest,
    ) -> Organization:
        org = self.repository.get_by_id(org_id)
        if not org:
            raise HTTPException(status_code=404, detail="Organization not found")
        org.commission_rate_percent = payload.commission_rate_percent
        org.employee_share_percent = payload.employee_share_percent
        org.updated_at = datetime.now(timezone.utc)
        record_audit_log(
            self.db,
            actor_user_id=admin_user.id,
            action="organization_financial_config_updated",
            entity_type="organization",
            entity_id=org.id,
            metadata={
                "commission_rate_percent": str(payload.commission_rate_percent),
                "employee_share_percent": str(payload.employee_share_percent),
            },
        )
        self.repository.commit()
        self.db.refresh(org)
        return org

    def admin_update_ledger_status(
        self,
        admin_user: User,
        entry_id: str,
        payload: AdminLedgerStatusUpdateRequest,
    ) -> FinancialLedgerEntry:
        entry = self.db.get(FinancialLedgerEntry, entry_id)
        if not entry:
            raise HTTPException(status_code=404, detail="Financial ledger entry not found")

        now = datetime.now(timezone.utc)
        if payload.adjustment_amount is not None:
            # Record adjustment as an immutable adjustment entry rather than overwriting original gross
            adj = FinancialLedgerEntry(
                organization_id=entry.organization_id,
                employee_id=entry.employee_id,
                booking_id=entry.booking_id,
                booking_reference=entry.booking_reference,
                entry_type="reversal" if payload.status == "reversed" else "adjustment",
                gross_amount=Decimal("0.00"),
                discount_amount=Decimal("0.00"),
                adjustment_amount=payload.adjustment_amount,
                platform_commission_amount=Decimal("0.00"),
                organization_share_amount=Decimal("0.00"),
                employee_payable_amount=payload.adjustment_amount,
                status=payload.status,
                settlement_reference=payload.settlement_reference,
                settled_at=now if payload.status == "paid" else None,
                notes=payload.notes or f"Adjustment for ledger {entry.id}",
            )
            self.db.add(adj)
            record_audit_log(
                self.db,
                actor_user_id=admin_user.id,
                action="ledger_adjustment_recorded",
                entity_type="financial_ledger",
                entity_id=entry.id,
                metadata={"adjustment_amount": str(payload.adjustment_amount), "status": payload.status},
            )
            self.repository.commit()
            self.db.refresh(adj)
            return adj

        entry.status = payload.status
        if payload.settlement_reference:
            entry.settlement_reference = payload.settlement_reference
        if payload.status == "paid":
            entry.settled_at = now
        if payload.notes:
            entry.notes = payload.notes
        record_audit_log(
            self.db,
            actor_user_id=admin_user.id,
            action="ledger_status_updated",
            entity_type="financial_ledger",
            entity_id=entry.id,
            metadata={"status": payload.status, "settlement_reference": entry.settlement_reference},
        )
        self.repository.commit()
        self.db.refresh(entry)
        return entry

    def get_organization_with_employees(self, org_id: str) -> dict:
        org = self.repository.get_by_id(org_id)
        if not org:
            raise HTTPException(status_code=404, detail="Organization not found")
        employees, total_employees = self.repository.list_org_employees(org.id, page=1, page_size=100)
        bookings, total_bookings = self.repository.list_org_bookings(org.id, page=1, page_size=50)
        return {
            "organization": org,
            "employees": employees,
            "total_employees": total_employees,
            "recent_bookings": bookings,
            "total_bookings": total_bookings,
        }

    # -------------------------
    # LEDGER ALLOCATION ON COMPLETION
    # -------------------------

    def record_booking_completion_ledger(self, booking: Booking, employee: Employee) -> FinancialLedgerEntry | None:
        if not booking.organization_id:
            return None
        existing = self.db.scalar(
            select(FinancialLedgerEntry).where(
                FinancialLedgerEntry.booking_id == booking.id,
                FinancialLedgerEntry.entry_type == "booking_earning",
            )
        )
        if existing:
            return existing
        org = self.repository.get_by_id(booking.organization_id)
        if not org:
            return None

        gross = _money(Decimal(booking.service_price_snapshot))
        comm_pct = Decimal(org.commission_rate_percent) / Decimal("100")
        emp_pct = Decimal(org.employee_share_percent) / Decimal("100")

        platform_comm = _money(gross * comm_pct)
        emp_payable = _money(gross * emp_pct)
        org_share = _money(gross - platform_comm - emp_payable)

        entry = FinancialLedgerEntry(
            organization_id=org.id,
            employee_id=employee.id,
            booking_id=booking.id,
            booking_reference=booking.booking_reference,
            entry_type="booking_earning",
            gross_amount=gross,
            discount_amount=Decimal("0.00"),
            adjustment_amount=Decimal("0.00"),
            platform_commission_amount=platform_comm,
            organization_share_amount=org_share,
            employee_payable_amount=emp_payable,
            status="payable",
            notes=f"Auto-calculated using org rates ({org.commission_rate_percent}% commission / {org.employee_share_percent}% employee)",
        )
        self.db.add(entry)
        self.db.flush()
        return entry

    # -------------------------
    # ORGANIZATION PORTAL OPERATIONS
    # -------------------------

    def get_my_organization(self, org_user: User, require_approved: bool = True) -> Organization:
        org = self.repository.get_by_owner_user_id(org_user.id)
        if not org:
            raise HTTPException(status_code=404, detail="Organization profile not found for this account")
        if require_approved and (not org.is_active or org.status != "approved"):
            raise HTTPException(
                status_code=403,
                detail=f"Organization access is restricted (status: {org.status}, active: {org.is_active})",
            )
        return org

    def update_my_organization(self, org_user: User, payload: OrganizationProfileUpdateRequest) -> Organization:
        org = self.get_my_organization(org_user, require_approved=False)
        for field, val in payload.model_dump(exclude_unset=True).items():
            if field == "contact_email" and val is not None:
                setattr(org, field, str(val).strip().lower())
            elif isinstance(val, str):
                setattr(org, field, val.strip())
            else:
                setattr(org, field, val)
        org.updated_at = datetime.now(timezone.utc)
        self.repository.commit()
        self.db.refresh(org)
        return org

    def get_my_dashboard(self, org_user: User) -> dict:
        org = self.get_my_organization(org_user, require_approved=False)

        total_agents = self.db.scalar(select(func.count(Employee.id)).where(Employee.organization_id == org.id)) or 0
        active_agents = (
            self.db.scalar(
                select(func.count(Employee.id)).where(
                    Employee.organization_id == org.id,
                    Employee.account_status == "active",
                )
            )
            or 0
        )
        inactive_agents = max(0, total_agents - active_agents)
        pending_verification = (
            self.db.scalar(
                select(func.count(Employee.id)).where(
                    Employee.organization_id == org.id,
                    Employee.verification_status == "pending",
                )
            )
            or 0
        )
        approved_agents = (
            self.db.scalar(
                select(func.count(Employee.id)).where(
                    Employee.organization_id == org.id,
                    Employee.verification_status == "approved",
                )
            )
            or 0
        )
        available_agents = (
            self.db.scalar(
                select(func.count(Employee.id)).where(
                    Employee.organization_id == org.id,
                    Employee.verification_status == "approved",
                    Employee.is_available.is_(True),
                    Employee.account_status == "active",
                )
            )
            or 0
        )

        def _booking_count(st: str) -> int:
            return (
                self.db.scalar(
                    select(func.count(Booking.id)).where(Booking.organization_id == org.id, Booking.status == st)
                )
                or 0
            )

        assigned_jobs = _booking_count("assigned")
        accepted_jobs = _booking_count("accepted")
        in_progress_jobs = _booking_count("in_progress")
        completed_jobs = _booking_count("completed")
        cancelled_jobs = _booking_count("cancelled")
        rejected_assignments = (
            self.db.scalar(
                select(func.count(BookingAssignment.id))
                .join(BookingAssignment.employee)
                .where(
                    Employee.organization_id == org.id,
                    BookingAssignment.employee_response_status == "rejected",
                )
            )
            or 0
        )
        open_bookings = self.db.scalar(select(func.count(Booking.id)).where(Booking.status == "confirmed")) or 0

        entries = self.repository.list_ledger_entries(org.id)
        total_emp_earnings = sum((float(e.employee_payable_amount) for e in entries if e.status != "reversed"), 0.0)
        total_org_earnings = sum((float(e.organization_share_amount) for e in entries if e.status != "reversed"), 0.0)
        pending_settlements = sum(
            (float(e.organization_share_amount + e.employee_payable_amount) for e in entries if e.status in {"pending", "approved", "payable", "processing"}),
            0.0,
        )

        return {
            "organization": org,
            "stats": {
                "total_agents": total_agents,
                "active_agents": active_agents,
                "inactive_agents": inactive_agents,
                "pending_verification_agents": pending_verification,
                "approved_agents": approved_agents,
                "available_agents": available_agents,
                "assigned_jobs": assigned_jobs,
                "pending_job_responses": assigned_jobs,
                "accepted_jobs": accepted_jobs,
                "in_progress_jobs": in_progress_jobs,
                "active_bookings": assigned_jobs + accepted_jobs + in_progress_jobs,
                "completed_bookings": completed_jobs,
                "rejected_assignments": rejected_assignments,
                "cancelled_jobs": cancelled_jobs,
                "open_bookings": open_bookings,
                "total_employee_earnings": round(total_emp_earnings, 2),
                "organization_earnings": round(total_org_earnings, 2),
                "pending_settlements": round(pending_settlements, 2),
            },
        }

    def onboard_org_employee(
        self,
        org_user: User,
        payload: OrganizationEmployeeCreateRequest,
    ) -> Employee:
        org = self.get_my_organization(org_user, require_approved=True)
        emp_repo = EmployeeRepository(self.db)
        existing_user = emp_repo.get_user_by_mobile(payload.mobile_number)
        if existing_user:
            if emp_repo.get_by_user_id(existing_user.id):
                raise HTTPException(status_code=409, detail="Employee profile already exists for this mobile number")
            if existing_user.role in {"admin", "organization", "organization_admin", "customer"}:
                raise HTTPException(
                    status_code=400,
                    detail=f"Existing '{existing_user.role}' account cannot be converted directly without platform invitation",
                )
            user = existing_user
        else:
            user = emp_repo.create_user_for_employee(
                mobile_number=payload.mobile_number,
                full_name=payload.full_name.strip(),
                email=str(payload.email).strip().lower() if payload.email else None,
            )

        code = f"EMP-{secrets.token_hex(3).upper()}"
        while emp_repo.get_by_code(code):
            code = f"EMP-{secrets.token_hex(3).upper()}"

        employee = emp_repo.create_employee(
            user_id=user.id,
            organization_id=org.id,
            employee_code=code,
            designation=payload.designation.strip(),
            date_of_joining=payload.date_of_joining,
            employment_type=payload.employment_type,
            department=payload.department,
            experience=payload.experience,
            skills=payload.skills,
            languages=payload.languages,
            compensation_notes=payload.compensation_notes,
            emergency_contact_name=payload.emergency_contact_name,
            emergency_contact_number=payload.emergency_contact_number,
            address=payload.address,
            city=payload.city,
            state=payload.state,
            pincode=payload.pincode,
            verification_status="pending",
            is_available=False,
            account_status="active",
        )
        self.repository.ensure_membership(org.id, user.id, membership_role="employee")
        record_audit_log(
            self.db,
            actor_user_id=org_user.id,
            action="organization_onboarded_employee",
            entity_type="employee",
            entity_id=employee.id,
            metadata={"organization_id": org.id, "employee_code": code, "verification_status": "pending"},
        )
        self.repository.commit()
        return emp_repo.get_by_id(employee.id)  # type: ignore[return-value]

    def list_org_employees(
        self,
        org_user: User,
        page: int,
        page_size: int,
        search: str | None = None,
        verification_status: str | None = None,
        is_available: bool | None = None,
        account_status: str | None = None,
        designation: str | None = None,
        joined_after: date | None = None,
    ) -> dict:
        org = self.get_my_organization(org_user, require_approved=True)
        items, total = self.repository.list_org_employees(
            org.id,
            page,
            page_size,
            search=search,
            verification_status=verification_status,
            is_available=is_available,
            account_status=account_status,
            designation=designation,
            joined_after=joined_after,
        )
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": math.ceil(total / page_size) if total > 0 else 0,
        }

    def get_org_employee_detail(self, org_user: User, employee_id: str) -> dict:
        org = self.get_my_organization(org_user, require_approved=True)
        emp = self.repository.get_org_employee(org.id, employee_id)
        if not emp:
            raise HTTPException(status_code=404, detail="Employee not found in your organization")

        assignments = self.repository.list_employee_jobs(emp.id)
        completed = sum(1 for a in assignments if a.booking and a.booking.status == "completed")
        accepted = sum(1 for a in assignments if a.employee_response_status == "accepted")
        rejected = sum(1 for a in assignments if a.employee_response_status == "rejected")
        cancelled = sum(1 for a in assignments if a.booking and a.booking.status == "cancelled")
        ratings = [a.booking.customer_rating for a in assignments if a.booking and a.booking.customer_rating]
        avg_rating = round(sum(ratings) / len(ratings), 2) if ratings else None

        entries = self.repository.list_ledger_entries(org.id, employee_id=emp.id)
        total_gross = sum((float(e.gross_amount) for e in entries), 0.0)
        total_payable = sum((float(e.employee_payable_amount) for e in entries), 0.0)
        paid_amount = sum((float(e.employee_payable_amount) for e in entries if e.status == "paid"), 0.0)

        active_booking = next(
            (a.booking for a in assignments if a.booking and a.booking.status in {"assigned", "accepted", "in_progress"}),
            None,
        )
        latest_loc = (
            self.db.scalar(select(EmployeeLocation).where(EmployeeLocation.booking_id == active_booking.id))
            if active_booking
            else None
        )

        return {
            "employee": emp,
            "performance": {
                "total_assignments": len(assignments),
                "accepted": accepted,
                "rejected": rejected,
                "completed": completed,
                "cancelled": cancelled,
                "acceptance_rate": round((accepted / len(assignments)) * 100, 1) if assignments else 0.0,
                "average_rating": avg_rating,
            },
            "earnings_summary": {
                "total_gross": round(total_gross, 2),
                "total_payable": round(total_payable, 2),
                "paid_amount": round(paid_amount, 2),
                "pending_amount": round(total_payable - paid_amount, 2),
            },
            "live_work": {
                "active_booking_id": active_booking.id if active_booking else None,
                "active_booking_reference": active_booking.booking_reference if active_booking else None,
                "active_booking_status": active_booking.status if active_booking else None,
                "latitude": float(latest_loc.latitude) if latest_loc else None,
                "longitude": float(latest_loc.longitude) if latest_loc else None,
                "last_update": latest_loc.recorded_at.isoformat() if latest_loc and latest_loc.recorded_at else None,
            },
        }

    def update_org_employee(
        self,
        org_user: User,
        employee_id: str,
        payload: OrganizationEmployeeUpdateRequest,
    ) -> Employee:
        org = self.get_my_organization(org_user, require_approved=True)
        emp = self.repository.get_org_employee(org.id, employee_id)
        if not emp:
            raise HTTPException(status_code=404, detail="Employee not found in your organization")

        updates = payload.model_dump(exclude_unset=True)
        if "full_name" in updates and emp.user:
            emp.user.full_name = updates.pop("full_name")
        if "email" in updates and emp.user:
            val = updates.pop("email")
            emp.user.email = str(val).strip().lower() if val else None

        for field, value in updates.items():
            setattr(emp, field, value)
        emp.updated_at = datetime.now(timezone.utc)
        record_audit_log(
            self.db,
            actor_user_id=org_user.id,
            action="organization_updated_employee",
            entity_type="employee",
            entity_id=emp.id,
            metadata={"organization_id": org.id},
        )
        self.repository.commit()
        return self.repository.get_org_employee(org.id, emp.id)  # type: ignore[return-value]

    def update_org_employee_status(
        self,
        org_user: User,
        employee_id: str,
        payload: OrganizationEmployeeStatusRequest,
    ) -> Employee:
        org = self.get_my_organization(org_user, require_approved=True)
        emp = self.repository.get_org_employee(org.id, employee_id)
        if not emp:
            raise HTTPException(status_code=404, detail="Employee not found in your organization")

        emp.account_status = payload.account_status
        if payload.account_status in {"inactive", "suspended", "terminated"}:
            emp.is_available = False
            if emp.user:
                emp.user.is_active = False
        elif payload.account_status == "active":
            if emp.user:
                emp.user.is_active = True
            if payload.is_available is not None:
                emp.is_available = payload.is_available

        emp.updated_at = datetime.now(timezone.utc)
        record_audit_log(
            self.db,
            actor_user_id=org_user.id,
            action="organization_employee_status_changed",
            entity_type="employee",
            entity_id=emp.id,
            metadata={"account_status": payload.account_status, "reason": payload.reason},
        )
        self.repository.commit()
        return self.repository.get_org_employee(org.id, emp.id)  # type: ignore[return-value]

    def list_org_employee_jobs(self, org_user: User, employee_id: str) -> list[dict]:
        org = self.get_my_organization(org_user, require_approved=True)
        emp = self.repository.get_org_employee(org.id, employee_id)
        if not emp:
            raise HTTPException(status_code=404, detail="Employee not found in your organization")
        assignments = self.repository.list_employee_jobs(emp.id)
        return [
            {
                "assignment_id": a.id,
                "booking_id": a.booking_id,
                "booking_reference": a.booking.booking_reference if a.booking else None,
                "service_name": a.booking.service_name_snapshot if a.booking else None,
                "booking_status": a.booking.status if a.booking else None,
                "employee_response_status": a.employee_response_status,
                "assigned_at": a.assigned_at.isoformat(),
                "employee_response_at": a.employee_response_at.isoformat() if a.employee_response_at else None,
                "customer_rating": a.booking.customer_rating if a.booking else None,
                "customer_feedback": a.booking.customer_feedback if a.booking else None,
            }
            for a in assignments
        ]

    def list_org_employee_documents(self, org_user: User, employee_id: str) -> list[EmployeeDocument]:
        org = self.get_my_organization(org_user, require_approved=True)
        emp = self.repository.get_org_employee(org.id, employee_id)
        if not emp:
            raise HTTPException(status_code=404, detail="Employee not found in your organization")
        return self.repository.list_employee_documents(emp.id)

    async def upload_org_employee_document(
        self,
        org_user: User,
        employee_id: str,
        document_type: DocumentType,
        file: UploadFile,
        document_number: str | None = None,
    ) -> EmployeeDocument:
        from app.modules.storage.service import StorageApplicationService

        org = self.get_my_organization(org_user, require_approved=True)
        emp = self.repository.get_org_employee(org.id, employee_id)
        if not emp:
            raise HTTPException(status_code=404, detail="Employee not found in your organization")

        storage_app = StorageApplicationService(self.db)
        file_obj = await storage_app.store_validated_object(
            owner_user_id=emp.user_id,
            entity_type="employee_document",
            entity_id=emp.id,
            document_type=document_type,
            file=file,
        )
        doc = EmployeeDocument(
            employee_id=emp.id,
            document_type=document_type,
            document_number=document_number,
            file_path=file_obj.object_key,
            file_object_id=file_obj.id,
            verification_status="pending",
        )
        self.db.add(doc)
        self.repository.commit()
        self.db.refresh(doc)
        return doc

    def list_org_bookings(
        self,
        org_user: User,
        page: int,
        page_size: int,
        status_filter: str | None = None,
    ) -> dict:
        org = self.get_my_organization(org_user, require_approved=True)
        items, total = self.repository.list_org_bookings(org.id, page, page_size, status_filter)
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": math.ceil(total / page_size) if total > 0 else 0,
        }

    def get_org_booking(self, org_user: User, booking_id: str) -> Booking:
        org = self.get_my_organization(org_user, require_approved=True)
        booking = BookingRepository(self.db).get_by_id(booking_id)
        if not booking or (booking.organization_id and booking.organization_id != org.id):
            raise HTTPException(status_code=404, detail="Booking not found for your organization")
        return booking

    def list_eligible_org_employees(self, org_user: User) -> list[Employee]:
        org = self.get_my_organization(org_user, require_approved=True)
        return self.repository.list_eligible_org_employees(org.id)

    def list_open_bookings_for_org(self, org_user: User, page: int, page_size: int) -> dict:
        self.get_my_organization(org_user, require_approved=True)
        items, total = BookingRepository(self.db).list_available_jobs(page, page_size)
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": math.ceil(total / page_size) if total > 0 else 0,
        }

    def assign_org_employee_to_booking(
        self,
        org_user: User,
        booking_id: str,
        payload: OrganizationBookingAssignRequest,
        allow_reassign: bool = False,
    ) -> Booking:
        org = self.get_my_organization(org_user, require_approved=True)
        booking_repo = BookingRepository(self.db)

        employee = booking_repo.get_employee_by_id(payload.employee_id)
        if not employee or employee.organization_id != org.id:
            raise HTTPException(
                status_code=403,
                detail="You can only assign agents belonging to your organization",
            )
        if not employee.user or not employee.user.is_active or employee.account_status != "active":
            raise HTTPException(status_code=400, detail="Agent account is inactive")
        if employee.verification_status != "approved":
            raise HTTPException(status_code=400, detail="Agent verification is not approved by SEVYA")
        if not employee.is_available:
            raise HTTPException(status_code=400, detail="Agent is currently unavailable")

        booking = booking_repo.get_by_id_for_update(booking_id)
        if not booking:
            raise HTTPException(status_code=404, detail="Booking not found")
        if booking.organization_id and booking.organization_id != org.id:
            raise HTTPException(status_code=403, detail="Booking belongs to another organization")
        allowed_statuses = {"confirmed", "assigned", "accepted"} if allow_reassign else {"confirmed", "assigned"}
        if booking.status not in allowed_statuses:
            raise HTTPException(
                status_code=400,
                detail=f"Booking in '{booking.status}' status cannot be assigned by organization",
            )

        previous = booking_repo.get_active_assignment(booking.id)
        if previous:
            previous.employee_response_status = "superseded"
            previous.employee_response_at = datetime.now(timezone.utc)

        assignment = booking_repo.create_assignment(
            booking_id=booking.id,
            employee_id=employee.id,
            assigned_by=org_user.id,
            assignment_notes=payload.assignment_notes or f"Assigned by {org.name}",
        )
        booking_repo.update_booking(booking, {"status": "assigned", "organization_id": org.id})

        NotificationService(self.db).create_notification(
            user_id=booking.customer_id,
            booking_id=booking.id,
            notification_type="partner_assigned",
            title="Care Partner Assigned",
            message=f"{org.name} has assigned {employee.user.full_name or employee.employee_code} to booking {booking.booking_reference}.",
        )
        record_audit_log(
            self.db,
            actor_user_id=org_user.id,
            action="organization_reassigned_booking" if allow_reassign else "organization_assigned_booking",
            entity_type="booking",
            entity_id=booking.id,
            metadata={"organization_id": org.id, "assignment_id": assignment.id, "employee_id": employee.id},
        )
        self.repository.commit()
        return booking_repo.get_by_id(booking.id)  # type: ignore[return-value]

    def list_org_assignments(self, org_user: User, page: int, page_size: int) -> dict:
        org = self.get_my_organization(org_user, require_approved=True)
        items, total = self.repository.list_org_assignments(org.id, page, page_size)
        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": math.ceil(total / page_size) if total > 0 else 0,
        }

    def list_org_agent_locations(self, org_user: User) -> list[dict]:
        org = self.get_my_organization(org_user, require_approved=True)
        rows = self.repository.list_active_org_locations(org.id)
        now = datetime.now(timezone.utc)
        out: list[dict] = []
        for b, loc in rows:
            partner = b.assigned_partner
            is_stale = True
            if loc and loc.recorded_at:
                rec = loc.recorded_at.replace(tzinfo=timezone.utc) if loc.recorded_at.tzinfo is None else loc.recorded_at
                is_stale = (now - rec).total_seconds() > settings.LOCATION_STALE_AFTER_SECONDS
            out.append(
                {
                    "booking_id": b.id,
                    "booking_reference": b.booking_reference,
                    "booking_status": b.status,
                    "service_name": b.service_name_snapshot,
                    "pickup_address": f"{b.address_line}, {b.city}",
                    "pickup_latitude": float(b.latitude) if b.latitude is not None else None,
                    "pickup_longitude": float(b.longitude) if b.longitude is not None else None,
                    "destination_name": b.destination_name,
                    "destination_address": f"{b.destination_address}, {b.destination_city}" if b.destination_address else None,
                    "destination_latitude": float(b.destination_latitude) if b.destination_latitude is not None else None,
                    "destination_longitude": float(b.destination_longitude) if b.destination_longitude is not None else None,
                    "agent": partner,
                    "agent_latitude": float(loc.latitude) if loc else None,
                    "agent_longitude": float(loc.longitude) if loc else None,
                    "accuracy": loc.accuracy if loc else None,
                    "recorded_at": loc.recorded_at.isoformat() if loc and loc.recorded_at else None,
                    "is_stale": is_stale,
                }
            )
        return out

    # -------------------------
    # EARNINGS, SETTLEMENTS & REPORTS
    # -------------------------

    def get_org_earnings(self, org_user: User, employee_id: str | None = None, status_filter: str | None = None) -> list[FinancialLedgerEntry]:
        org = self.get_my_organization(org_user, require_approved=True)
        return self.repository.list_ledger_entries(org.id, employee_id=employee_id, status_filter=status_filter)

    def get_org_earnings_summary(self, org_user: User) -> dict:
        org = self.get_my_organization(org_user, require_approved=True)
        entries = self.repository.list_ledger_entries(org.id)
        active = [e for e in entries if e.status != "reversed"]
        return {
            "commission_rate_percent": float(org.commission_rate_percent),
            "employee_share_percent": float(org.employee_share_percent),
            "total_gross": round(sum((float(e.gross_amount) for e in active), 0.0), 2),
            "total_platform_commission": round(sum((float(e.platform_commission_amount) for e in active), 0.0), 2),
            "total_organization_earnings": round(sum((float(e.organization_share_amount) for e in active), 0.0), 2),
            "total_employee_payable": round(sum((float(e.employee_payable_amount) for e in active), 0.0), 2),
            "paid_amount": round(sum((float(e.organization_share_amount + e.employee_payable_amount) for e in active if e.status == "paid"), 0.0), 2),
            "pending_settlement_amount": round(
                sum((float(e.organization_share_amount + e.employee_payable_amount) for e in active if e.status in {"pending", "approved", "payable", "processing"}), 0.0),
                2,
            ),
            "entry_count": len(entries),
        }

    def request_settlement(self, org_user: User, payload: SettlementRequestPayload) -> dict:
        org = self.get_my_organization(org_user, require_approved=True)
        entries = self.repository.list_ledger_entries(org.id, status_filter="payable")
        if payload.entry_ids:
            wanted = set(payload.entry_ids)
            entries = [e for e in entries if e.id in wanted]
        if not entries:
            raise HTTPException(status_code=400, detail="No payable ledger entries found to request settlement")

        for e in entries:
            e.status = "processing"
            if payload.notes:
                e.notes = payload.notes
        record_audit_log(
            self.db,
            actor_user_id=org_user.id,
            action="organization_requested_settlement",
            entity_type="organization",
            entity_id=org.id,
            metadata={"entry_count": len(entries)},
        )
        self.repository.commit()
        return {"requested_count": len(entries), "status": "processing"}

    def get_org_reports(
        self,
        org_user: User,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> dict:
        org = self.get_my_organization(org_user, require_approved=True)
        employees, _ = self.repository.list_org_employees(org.id, page=1, page_size=200)
        entries = self.repository.list_ledger_entries(org.id, start_date=start_date, end_date=end_date)

        emp_rows = []
        for emp in employees:
            jobs = self.repository.list_employee_jobs(emp.id)
            if start_date:
                jobs = [j for j in jobs if j.assigned_at.date() >= start_date]
            if end_date:
                jobs = [j for j in jobs if j.assigned_at.date() <= end_date]
            emp_entries = [e for e in entries if e.employee_id == emp.id and e.status != "reversed"]
            ratings = [j.booking.customer_rating for j in jobs if j.booking and j.booking.customer_rating]
            emp_rows.append(
                {
                    "employee_id": emp.id,
                    "employee_code": emp.employee_code,
                    "full_name": emp.user.full_name if emp.user else "-",
                    "designation": emp.designation,
                    "total_assigned": len(jobs),
                    "accepted": sum(1 for j in jobs if j.employee_response_status == "accepted"),
                    "rejected": sum(1 for j in jobs if j.employee_response_status == "rejected"),
                    "completed": sum(1 for j in jobs if j.booking and j.booking.status == "completed"),
                    "earnings": round(sum((float(e.employee_payable_amount) for e in emp_entries), 0.0), 2),
                    "average_rating": round(sum(ratings) / len(ratings), 2) if ratings else None,
                }
            )
        return {"organization_id": org.id, "employee_reports": emp_rows}

    def export_org_reports_csv(
        self,
        org_user: User,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> str:
        report = self.get_org_reports(org_user, start_date=start_date, end_date=end_date)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["Employee Code", "Full Name", "Designation", "Assigned", "Accepted", "Rejected", "Completed", "Earnings (INR)", "Avg Rating"])
        for row in report["employee_reports"]:
            writer.writerow([
                row["employee_code"],
                row["full_name"],
                row["designation"],
                row["total_assigned"],
                row["accepted"],
                row["rejected"],
                row["completed"],
                row["earnings"],
                row["average_rating"] or "",
            ])
        return buf.getvalue()
