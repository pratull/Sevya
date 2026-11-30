from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import create_access_token
from app.modules.auth.models import User


def _create_user(
    db_session: Session,
    mobile_number: str,
    role: str = "customer",
    full_name: str | None = None,
    is_active: bool = True,
    is_verified: bool = True,
) -> User:
    user = User(
        mobile_number=mobile_number,
        role=role,
        full_name=full_name,
        is_active=is_active,
        is_verified=is_verified,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


def _auth_header(user: User) -> dict[str, str]:
    token = create_access_token(user_id=user.id, role=user.role)
    return {"Authorization": f"Bearer {token}"}


def _onboard_employee(
    client: TestClient,
    admin: User,
    mobile_number: str = "+919900000001",
    full_name: str = "Suresh Kumar",
    email: str | None = "suresh@sevya.in",
    designation: str = "Field Companion",
) -> dict:
    resp = client.post(
        "/api/v1/employees",
        json={
            "mobile_number": mobile_number,
            "full_name": full_name,
            "email": email,
            "designation": designation,
            "date_of_joining": "2026-11-01",
            "employment_type": "full_time",
            "city": "Bengaluru",
            "state": "Karnataka",
            "pincode": "560001",
        },
        headers=_auth_header(admin),
    )
    assert resp.status_code == 201
    return resp.json()


def test_admin_create_employee_successfully(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919910000001", role="admin", full_name="Admin")
    emp = _onboard_employee(client, admin)

    assert emp["employee_code"].startswith("EMP-")
    assert emp["designation"] == "Field Companion"
    assert emp["employment_type"] == "full_time"
    assert emp["verification_status"] == "pending"
    assert emp["is_available"] is False
    assert emp["user"]["role"] == "employee"
    assert emp["user"]["mobile_number"] == "+919900000001"
    assert emp["user"]["is_active"] is True


def test_prevent_duplicate_employee_profile(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919910000002", role="admin")
    _onboard_employee(client, admin, mobile_number="+919900000002", email="dup@sevya.in")

    dup_resp = client.post(
        "/api/v1/employees",
        json={
            "mobile_number": "+919900000002",
            "full_name": "Duplicate Emp",
            "designation": "Care Specialist",
            "date_of_joining": "2026-11-05",
            "employment_type": "part_time",
        },
        headers=_auth_header(admin),
    )
    assert dup_resp.status_code == 409


def test_customer_denied_access_to_employee_endpoints(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919910000003", role="admin")
    emp = _onboard_employee(client, admin, mobile_number="+919900000003", email=None)
    customer = _create_user(db_session, "+919920000001", role="customer")
    headers = _auth_header(customer)

    assert client.get("/api/v1/employees/me", headers=headers).status_code == 403
    assert client.put("/api/v1/employees/me", json={"city": "Pune"}, headers=headers).status_code == 403
    assert client.get("/api/v1/employees/me/documents", headers=headers).status_code == 403
    assert client.get("/api/v1/employees", headers=headers).status_code == 403
    assert client.get(f"/api/v1/employees/{emp['id']}", headers=headers).status_code == 403
    assert (
        client.post(
            "/api/v1/employees",
            json={
                "mobile_number": "+919900000099",
                "full_name": "Nope",
                "designation": "Helper",
                "date_of_joining": "2026-11-01",
                "employment_type": "full_time",
            },
            headers=headers,
        ).status_code
        == 403
    )


def test_employee_denied_access_to_admin_endpoints(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919910000004", role="admin")
    emp = _onboard_employee(client, admin, mobile_number="+919900000004", email=None)
    emp_user = db_session.get(User, emp["user_id"])
    assert emp_user is not None
    headers = _auth_header(emp_user)

    assert client.get("/api/v1/employees", headers=headers).status_code == 403
    assert client.get(f"/api/v1/employees/{emp['id']}", headers=headers).status_code == 403
    assert (
        client.patch(
            f"/api/v1/employees/{emp['id']}/verification",
            json={"verification_status": "approved"},
            headers=headers,
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/employees/{emp['id']}/status",
            json={"is_active": False},
            headers=headers,
        ).status_code
        == 403
    )


def test_employee_get_and_update_own_profile(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919910000005", role="admin")
    emp = _onboard_employee(client, admin, mobile_number="+919900000005", email=None)
    emp_user = db_session.get(User, emp["user_id"])
    assert emp_user is not None
    headers = _auth_header(emp_user)

    me_resp = client.get("/api/v1/employees/me", headers=headers)
    assert me_resp.status_code == 200
    assert me_resp.json()["employee_code"] == emp["employee_code"]

    update_resp = client.put(
        "/api/v1/employees/me",
        json={
            "emergency_contact_name": "Meena Kumar",
            "emergency_contact_number": "+919988776655",
            "address": "12 Indiranagar",
            "city": "Bengaluru",
            "state": "Karnataka",
            "pincode": "560038",
            "is_available": True,
        },
        headers=headers,
    )
    assert update_resp.status_code == 200
    updated = update_resp.json()
    assert updated["emergency_contact_name"] == "Meena Kumar"
    assert updated["pincode"] == "560038"
    assert updated["is_available"] is True


def test_employee_cannot_change_role_code_or_verification_status(
    client: TestClient,
    db_session: Session,
):
    admin = _create_user(db_session, "+919910000006", role="admin")
    emp = _onboard_employee(client, admin, mobile_number="+919900000006", email=None)
    emp_user = db_session.get(User, emp["user_id"])
    assert emp_user is not None
    headers = _auth_header(emp_user)

    for forbidden in (
        {"role": "admin"},
        {"employee_code": "EMP-HACKED"},
        {"verification_status": "approved"},
        {"is_active": False},
        {"designation": "Director"},
    ):
        resp = client.put("/api/v1/employees/me", json=forbidden, headers=headers)
        assert resp.status_code == 422


def test_employee_upload_and_list_documents(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919910000007", role="admin")
    emp = _onboard_employee(client, admin, mobile_number="+919900000007", email=None)
    emp_user = db_session.get(User, emp["user_id"])
    assert emp_user is not None
    headers = _auth_header(emp_user)

    upload_resp = client.post(
        "/api/v1/employees/me/documents",
        data={"document_type": "aadhaar", "document_number": "1234-5678-9012"},
        files={"file": ("aadhaar.pdf", b"%PDF-1.4 sample content", "application/pdf")},
        headers=headers,
    )
    assert upload_resp.status_code == 201
    doc = upload_resp.json()
    assert doc["document_type"] == "aadhaar"
    assert doc["verification_status"] == "pending"
    assert "document_number" not in doc
    assert "file_path" not in doc

    list_resp = client.get("/api/v1/employees/me/documents", headers=headers)
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1
    assert list_resp.json()[0]["id"] == doc["id"]


def test_reject_invalid_document_type_and_oversized_file(
    client: TestClient,
    db_session: Session,
    monkeypatch,
):
    admin = _create_user(db_session, "+919910000008", role="admin")
    emp = _onboard_employee(client, admin, mobile_number="+919900000008", email=None)
    emp_user = db_session.get(User, emp["user_id"])
    assert emp_user is not None
    headers = _auth_header(emp_user)

    bad_ext = client.post(
        "/api/v1/employees/me/documents",
        data={"document_type": "pan"},
        files={"file": ("malware.exe", b"MZ", "application/octet-stream")},
        headers=headers,
    )
    assert bad_ext.status_code == 400

    monkeypatch.setattr(settings, "MAX_DOCUMENT_SIZE_BYTES", 10)
    oversized = client.post(
        "/api/v1/employees/me/documents",
        data={"document_type": "pan"},
        files={"file": ("pan.png", b"0123456789ABCDEF", "image/png")},
        headers=headers,
    )
    assert oversized.status_code == 413


def test_admin_approve_and_reject_verification(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919910000009", role="admin")
    emp = _onboard_employee(client, admin, mobile_number="+919900000009", email=None)
    headers = _auth_header(admin)

    # Rejecting without remarks must fail validation.
    missing_remarks = client.patch(
        f"/api/v1/employees/{emp['id']}/verification",
        json={"verification_status": "rejected"},
        headers=headers,
    )
    assert missing_remarks.status_code == 422

    rejected = client.patch(
        f"/api/v1/employees/{emp['id']}/verification",
        json={"verification_status": "rejected", "verification_remarks": "Blurry Aadhaar scan"},
        headers=headers,
    )
    assert rejected.status_code == 200
    assert rejected.json()["verification_status"] == "rejected"
    assert rejected.json()["verification_remarks"] == "Blurry Aadhaar scan"

    approved = client.patch(
        f"/api/v1/employees/{emp['id']}/verification",
        json={"verification_status": "approved", "verification_remarks": "Verified"},
        headers=headers,
    )
    assert approved.status_code == 200
    assert approved.json()["verification_status"] == "approved"


def test_inactive_employee_access_rejected(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919910000010", role="admin")
    emp = _onboard_employee(client, admin, mobile_number="+919900000010", email=None)
    emp_user = db_session.get(User, emp["user_id"])
    assert emp_user is not None

    deactivated = client.patch(
        f"/api/v1/employees/{emp['id']}/status",
        json={"is_active": False, "reason": "On leave"},
        headers=_auth_header(admin),
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["user"]["is_active"] is False

    # Same status again must be rejected.
    noop = client.patch(
        f"/api/v1/employees/{emp['id']}/status",
        json={"is_active": False},
        headers=_auth_header(admin),
    )
    assert noop.status_code == 400

    # Inactive employee cannot access self-service endpoints.
    assert client.get("/api/v1/employees/me", headers=_auth_header(emp_user)).status_code == 403


def test_admin_list_employees_pagination_and_filters(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919910000011", role="admin")
    emp1 = _onboard_employee(client, admin, mobile_number="+919900000011", full_name="Anil Verma", email="anil@sevya.in")
    emp2 = _onboard_employee(client, admin, mobile_number="+919900000012", full_name="Neha Joshi", email="neha@sevya.in")

    headers = _auth_header(admin)
    client.patch(
        f"/api/v1/employees/{emp1['id']}/verification",
        json={"verification_status": "approved"},
        headers=headers,
    )
    client.patch(
        f"/api/v1/employees/{emp2['id']}",
        json={"is_available": True},
        headers=headers,
    )

    page1 = client.get("/api/v1/employees?page=1&page_size=1", headers=headers)
    assert page1.status_code == 200
    assert page1.json()["total"] == 2
    assert page1.json()["total_pages"] == 2
    assert len(page1.json()["items"]) == 1

    by_code = client.get(f"/api/v1/employees?search={emp1['employee_code']}", headers=headers)
    assert by_code.status_code == 200
    assert by_code.json()["total"] == 1

    by_status = client.get("/api/v1/employees?verification_status=approved", headers=headers)
    assert by_status.status_code == 200
    assert by_status.json()["total"] == 1
    assert by_status.json()["items"][0]["id"] == emp1["id"]

    by_avail = client.get("/api/v1/employees?is_available=true", headers=headers)
    assert by_avail.status_code == 200
    assert by_avail.json()["total"] == 1
    assert by_avail.json()["items"][0]["id"] == emp2["id"]
