from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.modules.auth.models import User


def _create_user(
    db_session: Session,
    mobile_number: str,
    role: str = "customer",
    full_name: str | None = None,
    email: str | None = None,
    is_active: bool = True,
    is_verified: bool = True,
) -> User:
    user = User(
        mobile_number=mobile_number,
        role=role,
        full_name=full_name,
        email=email,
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


def test_customer_get_own_profile(client: TestClient, db_session: Session):
    customer = _create_user(
        db_session,
        mobile_number="+919800000001",
        full_name="Asha Rao",
        email="asha@example.com",
    )

    resp = client.get("/api/v1/users/me", headers=_auth_header(customer))
    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == customer.id
    assert body["mobile_number"] == "+919800000001"
    assert body["full_name"] == "Asha Rao"
    assert body["email"] == "asha@example.com"
    assert body["role"] == "customer"
    assert body["profile_completed"] is False
    assert "otp_hash" not in body
    assert "token_hash" not in body


def test_customer_update_own_profile(client: TestClient, db_session: Session):
    customer = _create_user(db_session, mobile_number="+919800000002")

    payload = {
        "full_name": "Rohan Sharma",
        "email": "Rohan.Sharma@Example.com",
        "gender": "male",
        "date_of_birth": "1995-04-12",
        "address_line": "42 MG Road",
        "city": "Bengaluru",
        "state": "Karnataka",
        "pincode": "560001",
    }
    resp = client.put("/api/v1/users/me", json=payload, headers=_auth_header(customer))
    assert resp.status_code == 200
    body = resp.json()
    assert body["full_name"] == "Rohan Sharma"
    assert body["email"] == "rohan.sharma@example.com"
    assert body["gender"] == "male"
    assert body["date_of_birth"] == "1995-04-12"
    assert body["address_line"] == "42 MG Road"
    assert body["city"] == "Bengaluru"
    assert body["state"] == "Karnataka"
    assert body["pincode"] == "560001"
    assert body["profile_completed"] is True


def test_customer_reject_unauthorized_profile_changes(client: TestClient, db_session: Session):
    customer = _create_user(db_session, mobile_number="+919800000003")

    for forbidden_payload in (
        {"role": "admin"},
        {"is_active": False},
        {"is_verified": False},
        {"mobile_number": "+919999999999"},
        {"id": "custom-id"},
    ):
        resp = client.put(
            "/api/v1/users/me",
            json=forbidden_payload,
            headers=_auth_header(customer),
        )
        assert resp.status_code == 422

    assert client.get("/api/v1/users/me").status_code == 401
    assert client.put("/api/v1/users/me", json={"full_name": "Anon"}).status_code == 401


def test_customer_reject_duplicate_email(client: TestClient, db_session: Session):
    _create_user(db_session, mobile_number="+919800000004", email="taken@example.com")
    customer2 = _create_user(db_session, mobile_number="+919800000005")

    resp = client.put(
        "/api/v1/users/me",
        json={"email": "TAKEN@example.com"},
        headers=_auth_header(customer2),
    )
    assert resp.status_code == 409
    assert resp.json()["detail"] == "Email address is already in use"


def test_customer_reject_invalid_profile_inputs(client: TestClient, db_session: Session):
    customer = _create_user(db_session, mobile_number="+919800000006")

    assert (
        client.put(
            "/api/v1/users/me",
            json={"pincode": "012345"},
            headers=_auth_header(customer),
        ).status_code
        == 422
    )
    assert (
        client.put(
            "/api/v1/users/me",
            json={"date_of_birth": date.today().isoformat()},
            headers=_auth_header(customer),
        ).status_code
        == 422
    )


def test_admin_list_search_and_filter_users(client: TestClient, db_session: Session):
    admin = _create_user(db_session, mobile_number="+919810000001", role="admin", full_name="Admin One")
    _create_user(db_session, mobile_number="+919810000002", role="customer", full_name="Priya Nair")
    _create_user(db_session, mobile_number="+919810000099", role="employee", full_name="Vikram Mehta", is_active=False)

    page1 = client.get("/api/v1/users?page=1&page_size=2", headers=_auth_header(admin))
    assert page1.status_code == 200
    assert page1.json()["total"] == 3
    assert len(page1.json()["items"]) == 2

    by_name = client.get("/api/v1/users?search=priya", headers=_auth_header(admin))
    assert by_name.status_code == 200
    assert by_name.json()["total"] == 1
    assert by_name.json()["items"][0]["full_name"] == "Priya Nair"

    by_mobile = client.get("/api/v1/users?search=000099", headers=_auth_header(admin))
    assert by_mobile.status_code == 200
    assert by_mobile.json()["total"] == 1

    by_role = client.get("/api/v1/users?role=employee", headers=_auth_header(admin))
    assert by_role.status_code == 200
    assert by_role.json()["total"] == 1
    assert by_role.json()["items"][0]["role"] == "employee"


def test_reject_customer_and_employee_access_to_admin_apis(client: TestClient, db_session: Session):
    customer = _create_user(db_session, mobile_number="+919820000001", role="customer")
    employee = _create_user(db_session, mobile_number="+919820000002", role="employee")
    target = _create_user(db_session, mobile_number="+919820000003", role="customer")

    for actor in (customer, employee):
        headers = _auth_header(actor)
        assert client.get("/api/v1/users", headers=headers).status_code == 403
        assert client.get(f"/api/v1/users/{target.id}", headers=headers).status_code == 403
        assert (
            client.patch(
                f"/api/v1/users/{target.id}/status",
                json={"is_active": False},
                headers=headers,
            ).status_code
            == 403
        )


def test_admin_get_user_details(client: TestClient, db_session: Session):
    admin = _create_user(db_session, mobile_number="+919830000001", role="admin")
    target = _create_user(db_session, mobile_number="+919830000002", full_name="Target User")

    resp = client.get(f"/api/v1/users/{target.id}", headers=_auth_header(admin))
    assert resp.status_code == 200
    assert resp.json()["id"] == target.id

    unknown = client.get(
        "/api/v1/users/00000000-0000-0000-0000-000000000000",
        headers=_auth_header(admin),
    )
    assert unknown.status_code == 404


def test_admin_activate_and_deactivate_user_and_reject_self_deactivation(
    client: TestClient,
    db_session: Session,
):
    admin = _create_user(db_session, mobile_number="+919840000001", role="admin")
    target = _create_user(db_session, mobile_number="+919840000002", is_active=True)
    headers = _auth_header(admin)

    deactivate_resp = client.patch(
        f"/api/v1/users/{target.id}/status",
        json={"is_active": False, "reason": "Policy violation"},
        headers=headers,
    )
    assert deactivate_resp.status_code == 200
    assert deactivate_resp.json()["is_active"] is False

    # Inactive user cannot access protected endpoints.
    assert client.get("/api/v1/users/me", headers=_auth_header(target)).status_code == 403

    activate_resp = client.patch(
        f"/api/v1/users/{target.id}/status",
        json={"is_active": True, "reason": "Resolved"},
        headers=headers,
    )
    assert activate_resp.status_code == 200
    assert activate_resp.json()["is_active"] is True

    self_deactivate = client.patch(
        f"/api/v1/users/{admin.id}/status",
        json={"is_active": False},
        headers=headers,
    )
    assert self_deactivate.status_code == 400
    assert self_deactivate.json()["detail"] == "Admins cannot deactivate their own account"
