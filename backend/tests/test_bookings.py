from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.modules.auth.models import User


def _create_user(db_session: Session, mobile: str, role: str = "customer", full_name: str = "User") -> User:
    user = User(mobile_number=mobile, role=role, full_name=full_name, is_active=True, is_verified=True)
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


def _auth_header(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id, user.role)}"}


def _setup_service(client: TestClient, admin: User, slug: str = "daily-errands", price: str = "500.00") -> dict:
    resp = client.post(
        "/api/v1/services",
        json={
            "name": "Everyday Errands",
            "slug": slug,
            "short_description": "Help with groceries and pharmacy.",
            "description": "Dedicated partner for daily errands.",
            "category": "Daily Assistance",
            "base_price": price,
            "estimated_duration_minutes": 90,
        },
        headers=_auth_header(admin),
    )
    assert resp.status_code == 201
    return resp.json()


def _setup_employee(
    client: TestClient,
    admin: User,
    db_session: Session,
    mobile: str,
    full_name: str,
    approve: bool = True,
    available: bool = True,
) -> tuple[dict, User]:
    emp = client.post(
        "/api/v1/employees",
        json={
            "mobile_number": mobile,
            "full_name": full_name,
            "designation": "Care Companion",
            "date_of_joining": "2026-11-01",
            "employment_type": "full_time",
        },
        headers=_auth_header(admin),
    ).json()
    if approve:
        client.patch(
            f"/api/v1/employees/{emp['id']}/verification",
            json={"verification_status": "approved"},
            headers=_auth_header(admin),
        )
    if available:
        client.patch(
            f"/api/v1/employees/{emp['id']}",
            json={"is_available": True},
            headers=_auth_header(admin),
        )
    emp_user = db_session.get(User, emp["user_id"])
    assert emp_user is not None
    return emp, emp_user


def _booking_payload(service_id: str) -> dict:
    return {
        "service_id": service_id,
        "scheduled_date": (date.today() + timedelta(days=1)).isoformat(),
        "scheduled_start_time": "10:00:00",
        "scheduled_end_time": "11:30:00",
        "address_line": "10 Residency Road",
        "city": "Bengaluru",
        "state": "Karnataka",
        "pincode": "560025",
        "customer_notes": "Ring bell twice",
    }


def test_customer_create_booking_captures_snapshot_and_isolates_access(
    client: TestClient,
    db_session: Session,
):
    admin = _create_user(db_session, "+919600000001", role="admin")
    customer1 = _create_user(db_session, "+919600000002", role="customer", full_name="Cust One")
    customer2 = _create_user(db_session, "+919600000003", role="customer", full_name="Cust Two")
    svc = _setup_service(client, admin, price="500.00")

    create_resp = client.post(
        "/api/v1/bookings",
        json=_booking_payload(svc["id"]),
        headers=_auth_header(customer1),
    )
    assert create_resp.status_code == 201
    booking = create_resp.json()
    assert booking["booking_reference"].startswith("SEV-")
    assert booking["status"] == "pending"
    assert booking["service_name_snapshot"] == "Everyday Errands"
    assert booking["service_price_snapshot"] == "500.00"

    # Changing service price later must not alter existing booking snapshot.
    client.put(
        f"/api/v1/services/{svc['id']}",
        json={"base_price": "950.00"},
        headers=_auth_header(admin),
    )
    fetched = client.get(f"/api/v1/bookings/{booking['id']}", headers=_auth_header(customer1)).json()
    assert fetched["service_price_snapshot"] == "500.00"

    # Other customer cannot access this booking.
    assert client.get(f"/api/v1/bookings/{booking['id']}", headers=_auth_header(customer2)).status_code == 403


def test_full_booking_lifecycle_and_reassignment_history(
    client: TestClient,
    db_session: Session,
):
    admin = _create_user(db_session, "+919610000001", role="admin")
    customer = _create_user(db_session, "+919610000002", role="customer", full_name="Meera")
    svc = _setup_service(client, admin, slug="hospital-visit", price="800.00")
    emp1, emp1_user = _setup_employee(client, admin, db_session, "+919610000003", "Partner One")
    emp2, emp2_user = _setup_employee(client, admin, db_session, "+919610000004", "Partner Two")
    unverified_emp, _ = _setup_employee(
        client, admin, db_session, "+919610000005", "Unverified", approve=False, available=True
    )

    admin_headers = _auth_header(admin)
    booking = client.post(
        "/api/v1/bookings",
        json=_booking_payload(svc["id"]),
        headers=_auth_header(customer),
    ).json()

    # Cannot assign before confirming.
    assert (
        client.post(
            f"/api/v1/bookings/admin/{booking['id']}/assign",
            json={"employee_id": emp1["id"]},
            headers=admin_headers,
        ).status_code
        == 400
    )

    # Confirm booking.
    confirmed = client.patch(
        f"/api/v1/bookings/admin/{booking['id']}/status",
        json={"status": "confirmed"},
        headers=admin_headers,
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "confirmed"

    # Cannot assign unverified employee.
    assert (
        client.post(
            f"/api/v1/bookings/admin/{booking['id']}/assign",
            json={"employee_id": unverified_emp["id"]},
            headers=admin_headers,
        ).status_code
        == 400
    )

    # Assign emp1 -> emp1 rejects -> status returns to confirmed.
    assigned = client.post(
        f"/api/v1/bookings/admin/{booking['id']}/assign",
        json={"employee_id": emp1["id"], "assignment_notes": "Initial assignment"},
        headers=admin_headers,
    )
    assert assigned.status_code == 200
    assert assigned.json()["status"] == "assigned"

    rejected = client.patch(
        f"/api/v1/bookings/employee/{booking['id']}/response",
        json={"employee_response_status": "rejected", "assignment_notes": "Schedule conflict"},
        headers=_auth_header(emp1_user),
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "confirmed"

    # Reassign to emp2 -> emp2 accepts -> in_progress -> completed.
    reassigned = client.post(
        f"/api/v1/bookings/admin/{booking['id']}/reassign",
        json={"employee_id": emp2["id"], "assignment_notes": "Backup partner"},
        headers=admin_headers,
    )
    assert reassigned.status_code == 200
    assert reassigned.json()["status"] == "assigned"

    accepted = client.patch(
        f"/api/v1/bookings/employee/{booking['id']}/response",
        json={"employee_response_status": "accepted"},
        headers=_auth_header(emp2_user),
    )
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "accepted"

    in_prog = client.patch(
        f"/api/v1/bookings/employee/{booking['id']}/status",
        json={"status": "in_progress"},
        headers=_auth_header(emp2_user),
    )
    assert in_prog.status_code == 200
    assert in_prog.json()["status"] == "in_progress"

    completed = client.patch(
        f"/api/v1/bookings/employee/{booking['id']}/status",
        json={"status": "completed"},
        headers=_auth_header(emp2_user),
    )
    assert completed.status_code == 200
    assert completed.json()["status"] == "completed"

    # Assignment history preserves both emp1 and emp2 records.
    history = client.get(
        f"/api/v1/bookings/admin/{booking['id']}/assignments",
        headers=admin_headers,
    )
    assert history.status_code == 200
    assert len(history.json()) == 2


def test_customer_cancel_booking_and_rbac(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919620000001", role="admin")
    customer = _create_user(db_session, "+919620000002", role="customer")
    svc = _setup_service(client, admin, slug="travel-help")

    booking = client.post(
        "/api/v1/bookings",
        json=_booking_payload(svc["id"]),
        headers=_auth_header(customer),
    ).json()

    # Customer cannot access admin bookings list.
    assert client.get("/api/v1/bookings/admin", headers=_auth_header(customer)).status_code == 403

    cancelled = client.patch(
        f"/api/v1/bookings/{booking['id']}/cancel",
        json={"cancellation_reason": "Plans changed"},
        headers=_auth_header(customer),
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["cancellation_reason"] == "Plans changed"

    # Cannot cancel twice.
    assert (
        client.patch(
            f"/api/v1/bookings/{booking['id']}/cancel",
            json={"cancellation_reason": "Again"},
            headers=_auth_header(customer),
        ).status_code
        == 400
    )


def test_home_nurse_minimum_one_week_booking_and_driver_flags(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919620000001", role="admin")
    customer = _create_user(db_session, "+919620000002", role="customer", full_name="Rao")

    nurse_svc = client.post(
        "/api/v1/services",
        json={
            "name": "Home Nurse Service",
            "slug": "home-nurse-service-test",
            "short_description": "In-home nursing care with live tracking.",
            "description": "Minimum 7-day booking with live GPS tracking.",
            "category": "Home Nurse Service",
            "base_price": "1500.00",
            "estimated_duration_minutes": 480,
            "includes_driver": False,
            "requires_live_tracking": True,
            "min_booking_days": 7,
            "booking_unit": "day",
        },
        headers=_auth_header(admin),
    )
    assert nurse_svc.status_code == 201
    svc_data = nurse_svc.json()
    assert svc_data["min_booking_days"] == 7
    assert svc_data["requires_live_tracking"] is True

    # Booking fewer than 7 days must fail
    bad_payload = _booking_payload(svc_data["id"])
    bad_payload["booking_days"] = 3
    bad_resp = client.post("/api/v1/bookings", json=bad_payload, headers=_auth_header(customer))
    assert bad_resp.status_code == 422

    # Booking 7 days succeeds and calculates total price = base_price * 7
    ok_payload = _booking_payload(svc_data["id"])
    ok_payload["booking_days"] = 7
    ok_resp = client.post("/api/v1/bookings", json=ok_payload, headers=_auth_header(customer))
    assert ok_resp.status_code == 201
    booking = ok_resp.json()
    assert booking["booking_days"] == 7
    assert booking["service_price_snapshot"] == "10500.00"
    assert booking["scheduled_end_date"] == (date.today() + timedelta(days=7)).isoformat()


def test_admin_analytics_endpoint_rbac_and_data(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919630000001", role="admin")
    customer = _create_user(db_session, "+919630000002", role="customer", full_name="Kavya")
    svc = _setup_service(client, admin, slug="analytics-svc", price="600.00")

    client.post("/api/v1/bookings", json=_booking_payload(svc["id"]), headers=_auth_header(customer))

    assert client.get("/api/v1/bookings/admin/analytics", headers=_auth_header(customer)).status_code == 403
    resp = client.get("/api/v1/bookings/admin/analytics", headers=_auth_header(admin))
    assert resp.status_code == 200
    data = resp.json()
    assert data["bookings_by_status"]["pending"] == 1
    assert data["bookings_by_service"][0]["service_name"] == "Everyday Errands"


def test_customer_rate_completed_booking_and_assigned_partner_summary(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919640000001", role="admin")
    customer = _create_user(db_session, "+919640000002", role="customer", full_name="Lakshmi")
    svc = _setup_service(client, admin, slug="rate-svc", price="700.00")
    emp, emp_user = _setup_employee(client, admin, db_session, "+919640000003", "Deepak")

    booking = client.post("/api/v1/bookings", json=_booking_payload(svc["id"]), headers=_auth_header(customer)).json()
    # Cannot rate before completion
    assert (
        client.post(
            f"/api/v1/bookings/{booking['id']}/rate",
            json={"rating": 5, "feedback": "Great"},
            headers=_auth_header(customer),
        ).status_code
        == 400
    )

    client.patch(f"/api/v1/bookings/admin/{booking['id']}/status", json={"status": "confirmed"}, headers=_auth_header(admin))
    client.post(f"/api/v1/bookings/admin/{booking['id']}/assign", json={"employee_id": emp["id"]}, headers=_auth_header(admin))
    client.patch(f"/api/v1/bookings/employee/{booking['id']}/response", json={"employee_response_status": "accepted"}, headers=_auth_header(emp_user))
    client.patch(f"/api/v1/bookings/employee/{booking['id']}/status", json={"status": "in_progress"}, headers=_auth_header(emp_user))
    client.patch(f"/api/v1/bookings/employee/{booking['id']}/status", json={"status": "completed"}, headers=_auth_header(emp_user))

    rated = client.post(
        f"/api/v1/bookings/{booking['id']}/rate",
        json={"rating": 5, "feedback": "Very polite and caring partner"},
        headers=_auth_header(customer),
    )
    assert rated.status_code == 200
    body = rated.json()
    assert body["customer_rating"] == 5
    assert body["customer_feedback"] == "Very polite and caring partner"
    assert body["assigned_partner"]["full_name"] == "Deepak"
    assert body["assigned_partner"]["verification_status"] == "approved"


def test_booking_service_specific_details_persistence(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919650000001", role="admin")
    customer = _create_user(db_session, "+919650000002", role="customer", full_name="Priya")
    svc = _setup_service(client, admin, slug="hospital-details-svc", price="999.00")

    payload = _booking_payload(svc["id"])
    payload["service_details"] = {
        "hospital_name": "Apollo Hospital",
        "visit_type": "Regular Checkup",
        "department_or_doctor": "Cardiology",
        "driver_pickup": "Round-Trip Pickup & Drop",
    }
    resp = client.post("/api/v1/bookings", json=payload, headers=_auth_header(customer))
    assert resp.status_code == 201
    data = resp.json()
    assert data["service_details"]["hospital_name"] == "Apollo Hospital"
    assert data["service_details"]["visit_type"] == "Regular Checkup"
