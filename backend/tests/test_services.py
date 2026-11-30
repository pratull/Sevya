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


def _create_service_payload(slug: str = "hospital-companion") -> dict:
    return {
        "name": "Hospital Visit Companion",
        "slug": slug,
        "short_description": "Trained companion for hospital visits.",
        "description": "End-to-end assistance during doctor consultations and tests.",
        "category": "Hospital Assistance",
        "base_price": "799.00",
        "estimated_duration_minutes": 180,
        "is_active": True,
        "is_bookable": True,
        "terms_and_conditions": "Non-medical assistance only.",
    }


def test_admin_create_and_update_service(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919700000001", role="admin")
    headers = _auth_header(admin)

    resp = client.post("/api/v1/services", json=_create_service_payload(), headers=headers)
    assert resp.status_code == 201
    svc = resp.json()
    assert svc["slug"] == "hospital-companion"
    assert svc["base_price"] == "799.00"
    assert svc["is_active"] is True
    assert svc["is_bookable"] is True

    update_resp = client.put(
        f"/api/v1/services/{svc['id']}",
        json={"base_price": "899.50", "estimated_duration_minutes": 240},
        headers=headers,
    )
    assert update_resp.status_code == 200
    assert update_resp.json()["base_price"] == "899.50"
    assert update_resp.json()["estimated_duration_minutes"] == 240


def test_customer_denied_admin_service_operations(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919700000002", role="admin")
    customer = _create_user(db_session, "+919700000003", role="customer")
    svc = client.post("/api/v1/services", json=_create_service_payload(), headers=_auth_header(admin)).json()

    cust_headers = _auth_header(customer)
    assert client.post("/api/v1/services", json=_create_service_payload("other-slug"), headers=cust_headers).status_code == 403
    assert client.get("/api/v1/services/admin", headers=cust_headers).status_code == 403
    assert client.get(f"/api/v1/services/admin/{svc['id']}", headers=cust_headers).status_code == 403
    assert client.put(f"/api/v1/services/{svc['id']}", json={"name": "Hack"}, headers=cust_headers).status_code == 403
    assert client.patch(f"/api/v1/services/{svc['id']}/status", json={"is_active": False}, headers=cust_headers).status_code == 403
    assert client.patch(f"/api/v1/services/{svc['id']}/bookability", json={"is_bookable": False}, headers=cust_headers).status_code == 403


def test_reject_duplicate_slug_and_invalid_price_or_duration(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919700000004", role="admin")
    headers = _auth_header(admin)

    assert client.post("/api/v1/services", json=_create_service_payload("dup-slug"), headers=headers).status_code == 201
    assert client.post("/api/v1/services", json=_create_service_payload("dup-slug"), headers=headers).status_code == 409

    bad_price = _create_service_payload("bad-price")
    bad_price["base_price"] = "-10.00"
    assert client.post("/api/v1/services", json=bad_price, headers=headers).status_code == 422

    bad_duration = _create_service_payload("bad-duration")
    bad_duration["estimated_duration_minutes"] = 0
    assert client.post("/api/v1/services", json=bad_duration, headers=headers).status_code == 422


def test_customer_sees_only_active_and_bookable_services(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919700000005", role="admin")
    headers = _auth_header(admin)

    s1 = client.post("/api/v1/services", json=_create_service_payload("active-bookable"), headers=headers).json()
    s2 = client.post("/api/v1/services", json=_create_service_payload("to-deactivate"), headers=headers).json()
    s3 = client.post("/api/v1/services", json=_create_service_payload("to-unbookable"), headers=headers).json()

    client.patch(f"/api/v1/services/{s2['id']}/status", json={"is_active": False}, headers=headers)
    client.patch(f"/api/v1/services/{s3['id']}/bookability", json={"is_bookable": False}, headers=headers)

    public_list = client.get("/api/v1/services")
    assert public_list.status_code == 200
    assert public_list.json()["total"] == 1
    assert public_list.json()["items"][0]["id"] == s1["id"]
    assert "is_active" not in public_list.json()["items"][0]

    assert client.get(f"/api/v1/services/{s1['id']}").status_code == 200
    assert client.get(f"/api/v1/services/{s2['id']}").status_code == 404
    assert client.get(f"/api/v1/services/{s3['id']}").status_code == 404

    # Admin still sees all 3 records intact.
    admin_list = client.get("/api/v1/services/admin", headers=headers)
    assert admin_list.status_code == 200
    assert admin_list.json()["total"] == 3
    assert client.get(f"/api/v1/services/admin/{s2['id']}", headers=headers).status_code == 200
