from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.modules.auth.models import User


def _create_user(db_session: Session, mobile: str, role: str = "customer") -> User:
    user = User(mobile_number=mobile, role=role, is_active=True, is_verified=True)
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


def _auth_header(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id, user.role)}"}


def _create_booking(client: TestClient, admin: User, customer: User) -> dict:
    svc = client.post(
        "/api/v1/services",
        json={
            "name": "Hospital Visit Companion",
            "slug": "hospital-visit-pay",
            "short_description": "Hospital visit help",
            "description": "Full assistance at hospital.",
            "category": "Hospital Assistance",
            "base_price": "799.00",
            "estimated_duration_minutes": 180,
        },
        headers=_auth_header(admin),
    ).json()

    booking = client.post(
        "/api/v1/bookings",
        json={
            "service_id": svc["id"],
            "scheduled_date": (date.today() + timedelta(days=1)).isoformat(),
            "scheduled_start_time": "09:30:00",
            "address_line": "15 Lavelle Road",
            "city": "Bengaluru",
            "state": "Karnataka",
            "pincode": "560001",
        },
        headers=_auth_header(customer),
    )
    assert booking.status_code == 201
    return booking.json()


def test_initiate_and_verify_payment_confirms_booking(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919500000001", role="admin")
    customer = _create_user(db_session, "+919500000002", role="customer")
    booking = _create_booking(client, admin, customer)
    cust_headers = _auth_header(customer)

    init_resp = client.post(
        "/api/v1/payments/initiate",
        json={"booking_id": booking["id"], "payment_method": "upi"},
        headers=cust_headers,
    )
    assert init_resp.status_code == 201
    payment = init_resp.json()
    assert payment["payment_reference"].startswith("PAY-")
    assert payment["amount"] == "799.00"
    assert payment["status"] == "created"
    assert payment["gateway_order_id"].startswith("order_")

    verify_resp = client.post(
        f"/api/v1/payments/{payment['id']}/verify",
        json={},
        headers=cust_headers,
    )
    assert verify_resp.status_code == 200
    assert verify_resp.json()["status"] == "paid"
    assert verify_resp.json()["gateway_payment_id"].startswith("pay_")

    # Booking automatically transitions from pending -> confirmed.
    updated_booking = client.get(f"/api/v1/bookings/{booking['id']}", headers=cust_headers).json()
    assert updated_booking["status"] == "confirmed"

    # Duplicate payment initiation for an already-paid booking is rejected with 409.
    dup_init = client.post(
        "/api/v1/payments/initiate",
        json={"booking_id": booking["id"], "payment_method": "card"},
        headers=cust_headers,
    )
    assert dup_init.status_code == 409


def test_payment_failure_and_admin_refund(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919510000001", role="admin")
    customer = _create_user(db_session, "+919510000002", role="customer")
    other = _create_user(db_session, "+919510000003", role="customer")
    booking = _create_booking(client, admin, customer)

    # Other customer cannot initiate payment for someone else's booking.
    assert (
        client.post(
            "/api/v1/payments/initiate",
            json={"booking_id": booking["id"], "payment_method": "card"},
            headers=_auth_header(other),
        ).status_code
        == 403
    )

    p1 = client.post(
        "/api/v1/payments/initiate",
        json={"booking_id": booking["id"], "payment_method": "card"},
        headers=_auth_header(customer),
    ).json()

    fail_resp = client.post(
        f"/api/v1/payments/{p1['id']}/verify",
        json={"simulate_failure": True, "failure_reason": "Insufficient funds"},
        headers=_auth_header(customer),
    )
    assert fail_resp.status_code == 402

    # Retry with a new payment attempt succeeds.
    p2 = client.post(
        "/api/v1/payments/initiate",
        json={"booking_id": booking["id"], "payment_method": "netbanking"},
        headers=_auth_header(customer),
    ).json()
    assert (
        client.post(
            f"/api/v1/payments/{p2['id']}/verify",
            json={},
            headers=_auth_header(customer),
        ).status_code
        == 200
    )

    # Admin can list and refund paid payments.
    admin_list = client.get("/api/v1/payments/admin", headers=_auth_header(admin))
    assert admin_list.status_code == 200
    assert admin_list.json()["total"] == 2

    # Customer cannot refund.
    assert (
        client.post(
            f"/api/v1/payments/{p2['id']}/refund",
            json={"reason": "Customer requested"},
            headers=_auth_header(customer),
        ).status_code
        == 403
    )

    refund_resp = client.post(
        f"/api/v1/payments/{p2['id']}/refund",
        json={"reason": "Booking cancelled by customer"},
        headers=_auth_header(admin),
    )
    assert refund_resp.status_code == 200
    assert refund_resp.json()["status"] == "refunded"
