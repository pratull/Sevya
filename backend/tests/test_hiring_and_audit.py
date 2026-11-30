from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.modules.audit.models import AuditLog
from app.modules.auth.models import User


def _create_user(db_session: Session, mobile: str, role: str = "customer") -> User:
    user = User(mobile_number=mobile, role=role, is_active=True, is_verified=True)
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


def _auth_header(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id, user.role)}"}


def _application_payload(mobile: str = "+919300000001") -> dict:
    return {
        "full_name": "Kavita Deshmukh",
        "mobile_number": mobile,
        "email": "kavita@example.com",
        "date_of_birth": "1992-08-15",
        "gender": "female",
        "address": "14 FC Road",
        "city": "Pune",
        "state": "Maharashtra",
        "pincode": "411004",
        "preferred_designation": "Care Companion",
        "employment_type": "full_time",
        "experience": "3 years elder care",
        "languages": "English, Hindi, Marathi",
        "introduction": "Passionate about helping seniors.",
        "emergency_contact_name": "Sunil Deshmukh",
        "emergency_contact_number": "+919300000099",
        "consent_given": True,
    }


def test_hiring_application_review_and_onboarding_workflow(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919300000000", role="admin")
    admin_headers = _auth_header(admin)

    # 1. Public applicant submits application
    sub_resp = client.post("/api/v1/employee-applications", json=_application_payload())
    assert sub_resp.status_code == 201
    app_data = sub_resp.json()
    assert app_data["application_reference"].startswith("APP-")
    assert app_data["status"] == "submitted"

    # Applicant cannot submit duplicate active application
    assert client.post("/api/v1/employee-applications", json=_application_payload()).status_code == 409

    # 2. Upload application document
    doc_resp = client.post(
        f"/api/v1/employee-applications/{app_data['id']}/documents",
        data={"document_type": "identity_proof"},
        files={"file": ("id.pdf", b"%PDF-1.4 identity", "application/pdf")},
    )
    assert doc_resp.status_code == 201
    assert doc_resp.json()["original_filename"] == "id.pdf"

    # 3. Non-admin cannot access admin application endpoints
    customer = _create_user(db_session, "+919300000050", role="customer")
    assert client.get("/api/v1/employee-applications/admin", headers=_auth_header(customer)).status_code == 403

    # 4. Admin lists, reviews, approves, and onboards
    list_resp = client.get("/api/v1/employee-applications/admin?status=submitted", headers=admin_headers)
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1

    # Cannot onboard before approval
    assert client.post(
        f"/api/v1/employee-applications/admin/{app_data['id']}/onboard",
        headers=admin_headers,
    ).status_code == 400

    assert client.patch(
        f"/api/v1/employee-applications/admin/{app_data['id']}/status",
        json={"status": "under_review", "admin_remarks": "Checking docs"},
        headers=admin_headers,
    ).status_code == 200

    # Cannot skip straight to approved without strict interview
    assert client.patch(
        f"/api/v1/employee-applications/admin/{app_data['id']}/status",
        json={"status": "approved", "admin_remarks": "Skipping interview"},
        headers=admin_headers,
    ).status_code == 400

    # Schedule strict interview
    assert client.patch(
        f"/api/v1/employee-applications/admin/{app_data['id']}/interview",
        json={
            "action": "schedule",
            "interview_scheduled_at": "2026-12-01T10:00:00Z",
            "interview_notes": "Panel interview scheduled",
        },
        headers=admin_headers,
    ).status_code == 200

    # Score below 7 cannot pass strict interview
    assert client.patch(
        f"/api/v1/employee-applications/admin/{app_data['id']}/interview",
        json={
            "action": "pass",
            "interview_score": 5,
            "interview_notes": "Needs more experience",
        },
        headers=admin_headers,
    ).status_code == 422

    # Pass strict interview (score >= 7)
    pass_resp = client.patch(
        f"/api/v1/employee-applications/admin/{app_data['id']}/interview",
        json={
            "action": "pass",
            "interview_score": 9,
            "interview_notes": "Strong clinical & caregiving background",
        },
        headers=admin_headers,
    )
    assert pass_resp.status_code == 200
    assert pass_resp.json()["interview_status"] == "passed"

    assert client.patch(
        f"/api/v1/employee-applications/admin/{app_data['id']}/status",
        json={"status": "approved", "admin_remarks": "Good fit"},
        headers=admin_headers,
    ).status_code == 200

    onboard_resp = client.post(
        f"/api/v1/employee-applications/admin/{app_data['id']}/onboard",
        headers=admin_headers,
    )
    assert onboard_resp.status_code == 200
    assert onboard_resp.json()["status"] == "onboarded"
    employee_id = onboard_resp.json()["onboarded_employee_id"]
    assert employee_id is not None

    # Duplicate onboarding prevented
    assert client.post(
        f"/api/v1/employee-applications/admin/{app_data['id']}/onboard",
        headers=admin_headers,
    ).status_code == 409

    # Audit logs recorded
    logs = db_session.scalars(select(AuditLog).where(AuditLog.entity_id == app_data["id"])).all()
    assert len(logs) >= 3


def test_employee_availability_requires_approval_and_document_review(
    client: TestClient,
    db_session: Session,
):
    admin = _create_user(db_session, "+919310000001", role="admin")
    admin_headers = _auth_header(admin)

    emp = client.post(
        "/api/v1/employees",
        json={
            "mobile_number": "+919310000002",
            "full_name": "Vikram Singh",
            "designation": "Travel Companion",
            "date_of_joining": "2026-11-01",
            "employment_type": "full_time",
        },
        headers=admin_headers,
    ).json()

    emp_user = db_session.get(User, emp["user_id"])
    assert emp_user is not None
    emp_headers = _auth_header(emp_user)

    # Unapproved employee cannot become available
    avail_fail = client.patch(
        "/api/v1/employees/me/availability",
        json={"is_available": True},
        headers=emp_headers,
    )
    assert avail_fail.status_code == 400

    # Upload document -> admin reviews document -> approves employee -> availability succeeds
    doc = client.post(
        "/api/v1/employees/me/documents",
        data={"document_type": "pan"},
        files={"file": ("pan.png", b"\x89PNG\r\n\x1a\n", "image/png")},
        headers=emp_headers,
    ).json()

    doc_review = client.patch(
        f"/api/v1/employees/{emp['id']}/documents/{doc['id']}",
        json={"verification_status": "approved", "admin_remarks": "Clear PAN"},
        headers=admin_headers,
    )
    assert doc_review.status_code == 200
    assert doc_review.json()["verification_status"] == "approved"

    assert client.patch(
        f"/api/v1/employees/{emp['id']}/verification",
        json={"verification_status": "approved"},
        headers=admin_headers,
    ).status_code == 200

    avail_ok = client.patch(
        "/api/v1/employees/me/availability",
        json={"is_available": True},
        headers=emp_headers,
    )
    assert avail_ok.status_code == 200
    assert avail_ok.json()["is_available"] is True
