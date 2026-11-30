from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.modules.auth.models import User


def test_complete_sevya_end_to_end_journey(
    client: TestClient,
    db_session: Session,
    capsys: pytest.CaptureFixture[str],
):
    # 1. Seed Admin
    admin = User(
        mobile_number="+919400000001",
        role="admin",
        full_name="Ops Admin",
        is_active=True,
        is_verified=True,
    )
    db_session.add(admin)
    db_session.commit()
    db_session.refresh(admin)
    admin_headers = {"Authorization": f"Bearer {create_access_token(admin.id, admin.role)}"}

    # 2. Admin creates a service
    svc = client.post(
        "/api/v1/services",
        json={
            "name": "Hospital Visit Companion",
            "slug": "e2e-hospital-companion",
            "short_description": "Accompany parents to hospital visits.",
            "description": "Full non-clinical coordination and companionship.",
            "category": "Hospital Assistance",
            "base_price": "799.00",
            "estimated_duration_minutes": 180,
        },
        headers=admin_headers,
    ).json()

    # 3. Admin onboards an employee -> Employee uploads document -> Admin approves -> Employee goes available
    emp = client.post(
        "/api/v1/employees",
        json={
            "mobile_number": "+919400000002",
            "full_name": "Ramesh Verma",
            "designation": "Care Companion",
            "date_of_joining": "2026-11-01",
            "employment_type": "full_time",
        },
        headers=admin_headers,
    ).json()

    # Employee logs in via OTP
    assert client.post("/api/v1/auth/send-otp", json={"mobile_number": "+919400000002"}).status_code == 200
    emp_otp = capsys.readouterr().out.strip().split(": ")[-1]
    emp_auth = client.post(
        "/api/v1/auth/verify-otp",
        json={"mobile_number": "+919400000002", "otp": emp_otp},
    ).json()
    emp_headers = {"Authorization": f"Bearer {emp_auth['access_token']}"}

    # Employee uploads verification doc & sets availability
    assert (
        client.post(
            "/api/v1/employees/me/documents",
            data={"document_type": "aadhaar"},
            files={"file": ("id.pdf", b"%PDF-1.4 id", "application/pdf")},
            headers=emp_headers,
        ).status_code
        == 201
    )
    assert client.put("/api/v1/employees/me", json={"is_available": True}, headers=emp_headers).status_code == 200

    # Admin inspects employee documents and approves verification
    admin_docs = client.get(f"/api/v1/employees/{emp['id']}/documents", headers=admin_headers)
    assert admin_docs.status_code == 200
    assert len(admin_docs.json()) == 1
    assert (
        client.patch(
            f"/api/v1/employees/{emp['id']}/verification",
            json={"verification_status": "approved"},
            headers=admin_headers,
        ).status_code
        == 200
    )

    # 4. Customer registers via OTP & completes profile
    assert client.post("/api/v1/auth/send-otp", json={"mobile_number": "+919400000003"}).status_code == 200
    cust_otp = capsys.readouterr().out.strip().split(": ")[-1]
    cust_auth = client.post(
        "/api/v1/auth/verify-otp",
        json={"mobile_number": "+919400000003", "otp": cust_otp},
    ).json()
    assert cust_auth["role"] == "customer"
    cust_headers = {"Authorization": f"Bearer {cust_auth['access_token']}"}

    prof = client.put(
        "/api/v1/users/me",
        json={
            "full_name": "Ananya Iyer",
            "email": "ananya@example.com",
            "address_line": "21 Indiranagar",
            "city": "Bengaluru",
            "state": "Karnataka",
            "pincode": "560038",
        },
        headers=cust_headers,
    )
    assert prof.status_code == 200
    assert prof.json()["profile_completed"] is True

    # 5. Customer browses services, creates booking, and completes payment (auto-confirms booking)
    public_svcs = client.get("/api/v1/services").json()
    assert public_svcs["total"] == 1

    booking = client.post(
        "/api/v1/bookings",
        json={
            "service_id": svc["id"],
            "scheduled_date": (date.today() + timedelta(days=1)).isoformat(),
            "scheduled_start_time": "10:00:00",
            "address_line": "21 Indiranagar",
            "city": "Bengaluru",
            "state": "Karnataka",
            "pincode": "560038",
        },
        headers=cust_headers,
    ).json()
    assert booking["status"] == "pending"

    pay = client.post(
        "/api/v1/payments/initiate",
        json={"booking_id": booking["id"], "payment_method": "upi"},
        headers=cust_headers,
    ).json()
    assert client.post(f"/api/v1/payments/{pay['id']}/verify", json={}, headers=cust_headers).status_code == 200

    # 6. Admin assigns approved & available employee
    assigned = client.post(
        f"/api/v1/bookings/admin/{booking['id']}/assign",
        json={"employee_id": emp["id"]},
        headers=admin_headers,
    )
    assert assigned.status_code == 200
    assert assigned.json()["status"] == "assigned"

    # 7. Employee accepts, starts, and completes the booking
    assert (
        client.patch(
            f"/api/v1/bookings/employee/{booking['id']}/response",
            json={"employee_response_status": "accepted"},
            headers=emp_headers,
        ).json()["status"]
        == "accepted"
    )
    assert (
        client.patch(
            f"/api/v1/bookings/employee/{booking['id']}/status",
            json={"status": "in_progress"},
            headers=emp_headers,
        ).json()["status"]
        == "in_progress"
    )
    assert (
        client.patch(
            f"/api/v1/bookings/employee/{booking['id']}/status",
            json={"status": "completed"},
            headers=emp_headers,
        ).json()["status"]
        == "completed"
    )

    # 8. Customer sees completed booking
    final_booking = client.get(f"/api/v1/bookings/{booking['id']}", headers=cust_headers).json()
    assert final_booking["status"] == "completed"
