from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from starlette.websockets import WebSocketDisconnect

from app.core.security import create_access_token
from app.infrastructure.maps.geocoding_provider import GeocodingProvider, GeocodingResult
from app.infrastructure.maps.routing_provider import RouteResult, RoutingProvider
from app.modules.auth.models import User
from app.modules.location.models import EmployeeLocation
import app.modules.location.router as location_router_module


class MockGeocodingProvider(GeocodingProvider):
    async def search(self, query: str, limit: int = 5) -> list[GeocodingResult]:
        return [
            GeocodingResult(
                display_name=f"{query}, Bengaluru, Karnataka, 560001, India",
                latitude=12.9716,
                longitude=77.5946,
                address_line="MG Road",
                city="Bengaluru",
                state="Karnataka",
                pincode="560001",
            )
        ][:limit]

    async def reverse(self, latitude: float, longitude: float) -> GeocodingResult | None:
        return GeocodingResult(
            display_name="Indiranagar 100 Feet Road, Bengaluru, Karnataka, 560038",
            latitude=latitude,
            longitude=longitude,
            address_line="100 Feet Road, Indiranagar",
            city="Bengaluru",
            state="Karnataka",
            pincode="560038",
        )


class MockRoutingProvider(RoutingProvider):
    async def get_route(
        self,
        start_lat: float,
        start_lon: float,
        end_lat: float,
        end_lon: float,
    ) -> RouteResult:
        return RouteResult(
            distance_meters=3450.5,
            duration_seconds=620.0,
            geometry_coordinates=[
                [start_lat, start_lon],
                [(start_lat + end_lat) / 2, (start_lon + end_lon) / 2],
                [end_lat, end_lon],
            ],
            provider="mock-osrm",
        )


def _create_user(db_session: Session, mobile: str, role: str = "customer", full_name: str = "User") -> User:
    user = User(mobile_number=mobile, role=role, full_name=full_name, is_active=True, is_verified=True)
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


def _auth_header(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id, user.role)}"}


def _setup_service(client: TestClient, admin: User, slug: str = "hospital-assist") -> dict:
    resp = client.post(
        "/api/v1/services",
        json={
            "name": "Hospital Visit Assistance",
            "slug": slug,
            "short_description": "Escort for hospital visits.",
            "description": "Full assistance for doctor consultations and diagnostics.",
            "category": "Hospital Assistance",
            "base_price": "799.00",
            "estimated_duration_minutes": 120,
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
) -> tuple[dict, User]:
    emp = client.post(
        "/api/v1/employees",
        json={
            "mobile_number": mobile,
            "full_name": full_name,
            "designation": "Care Partner",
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
    client.patch(
        f"/api/v1/employees/{emp['id']}",
        json={"is_available": True},
        headers=_auth_header(admin),
    )
    emp_user = db_session.get(User, emp["user_id"])
    assert emp_user is not None
    return emp, emp_user


def _create_paid_assigned_accepted_booking(
    client: TestClient,
    admin: User,
    customer: User,
    employee: dict,
    emp_user: User,
    service: dict,
    tracking_consent: bool = True,
) -> dict:
    booking_resp = client.post(
        "/api/v1/bookings",
        json={
            "service_id": service["id"],
            "scheduled_date": (date.today() + timedelta(days=1)).isoformat(),
            "scheduled_start_time": "10:00:00",
            "scheduled_end_time": "12:00:00",
            "address_line": "100 Feet Road, Indiranagar",
            "city": "Bengaluru",
            "state": "Karnataka",
            "pincode": "560038",
            "latitude": "12.978400",
            "longitude": "77.640800",
            "location_accuracy_meters": 12.5,
            "location_source": "map_click",
            "location_confirmed_at": datetime.now(timezone.utc).isoformat(),
            "tracking_consent": tracking_consent,
        },
        headers=_auth_header(customer),
    )
    assert booking_resp.status_code == 201
    booking = booking_resp.json()

    initiated = client.post(
        "/api/v1/payments/initiate",
        json={"booking_id": booking["id"], "payment_method": "upi"},
        headers=_auth_header(customer),
    ).json()
    client.post(
        f"/api/v1/payments/{initiated['id']}/verify",
        json={},
        headers=_auth_header(customer),
    )

    assign_resp = client.post(
        f"/api/v1/bookings/admin/{booking['id']}/assign",
        json={"employee_id": employee["id"]},
        headers=_auth_header(admin),
    )
    assert assign_resp.status_code == 200

    accept_resp = client.patch(
        f"/api/v1/bookings/employee/{booking['id']}/response",
        json={"employee_response_status": "accepted"},
        headers=_auth_header(emp_user),
    )
    assert accept_resp.status_code == 200
    return accept_resp.json()


def test_map_config_and_mocked_geocoding_routing(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(location_router_module, "get_geocoding_provider", lambda: MockGeocodingProvider())
    monkeypatch.setattr(location_router_module, "get_routing_provider", lambda: MockRoutingProvider())

    cfg_resp = client.get("/api/v1/location/config")
    assert cfg_resp.status_code == 200
    assert "OpenStreetMap" in cfg_resp.json()["map_attribution"]

    customer = _create_user(db_session, "+919111100001", role="customer", full_name="Anita")

    search_resp = client.get(
        "/api/v1/location/geocode/search?q=MG+Road&limit=3",
        headers=_auth_header(customer),
    )
    assert search_resp.status_code == 200
    results = search_resp.json()
    assert len(results) == 1
    assert results[0]["city"] == "Bengaluru"
    assert results[0]["pincode"] == "560001"

    reverse_resp = client.get(
        "/api/v1/location/geocode/reverse?lat=12.9784&lon=77.6408",
        headers=_auth_header(customer),
    )
    assert reverse_resp.status_code == 200
    assert reverse_resp.json()["address_line"] == "100 Feet Road, Indiranagar"

    route_resp = client.get(
        "/api/v1/location/route?start_lat=12.9716&start_lon=77.5946&end_lat=12.9784&end_lon=77.6408",
        headers=_auth_header(customer),
    )
    assert route_resp.status_code == 200
    route_data = route_resp.json()
    assert route_data["distance_meters"] == 3450.5
    assert route_data["duration_seconds"] == 620.0
    assert len(route_data["geometry_coordinates"]) == 3


def test_booking_location_persistence_and_tracking_lifecycle(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919111100010", role="admin", full_name="Admin")
    customer = _create_user(db_session, "+919111100011", role="customer", full_name="Customer")
    other_customer = _create_user(db_session, "+919111100012", role="customer", full_name="Other")
    service = _setup_service(client, admin)
    emp, emp_user = _setup_employee(client, admin, db_session, "+919111100013", "Ramesh")
    _, other_emp_user = _setup_employee(client, admin, db_session, "+919111100014", "Suresh")

    booking = _create_paid_assigned_accepted_booking(
        client, admin, customer, emp, emp_user, service, tracking_consent=True
    )
    assert Decimal(str(booking["latitude"])) == Decimal("12.978400")
    assert Decimal(str(booking["longitude"])) == Decimal("77.640800")
    assert booking["location_source"] == "map_click"
    assert booking["tracking_consent"] is True

    # Assigned employee posts valid location
    upd1 = client.post(
        "/api/v1/location/employee/update",
        json={
            "booking_id": booking["id"],
            "latitude": 12.971600,
            "longitude": 77.594600,
            "accuracy": 18.0,
        },
        headers=_auth_header(emp_user),
    )
    assert upd1.status_code == 200
    assert upd1.json()["tracking_active"] is True
    assert upd1.json()["is_stale"] is False

    # Immediate duplicate within threshold returns skipped message
    upd_dup = client.post(
        "/api/v1/location/employee/update",
        json={
            "booking_id": booking["id"],
            "latitude": 12.971601,
            "longitude": 77.594601,
            "accuracy": 18.0,
        },
        headers=_auth_header(emp_user),
    )
    assert upd_dup.status_code == 200
    assert upd_dup.json()["message"] == "Skipped duplicate update within threshold"

    # Poor GPS accuracy rejected
    upd_bad_acc = client.post(
        "/api/v1/location/employee/update",
        json={
            "booking_id": booking["id"],
            "latitude": 12.975000,
            "longitude": 77.610000,
            "accuracy": 500.0,
        },
        headers=_auth_header(emp_user),
    )
    assert upd_bad_acc.status_code == 400

    # Customer & Admin can fetch latest location; unrelated customer & unassigned employee cannot
    cust_latest = client.get(f"/api/v1/location/bookings/{booking['id']}/latest", headers=_auth_header(customer))
    assert cust_latest.status_code == 200
    assert float(cust_latest.json()["latitude"]) == pytest.approx(12.9716, abs=1e-4)

    admin_latest = client.get(f"/api/v1/location/bookings/{booking['id']}/latest", headers=_auth_header(admin))
    assert admin_latest.status_code == 200

    wrong_cust = client.get(f"/api/v1/location/bookings/{booking['id']}/latest", headers=_auth_header(other_customer))
    assert wrong_cust.status_code == 403

    wrong_emp_upd = client.post(
        "/api/v1/location/employee/update",
        json={"booking_id": booking["id"], "latitude": 12.972, "longitude": 77.595},
        headers=_auth_header(other_emp_user),
    )
    assert wrong_emp_upd.status_code == 403

    # Stale detection when recorded_at is older than LOCATION_STALE_AFTER_SECONDS
    loc_row = db_session.query(EmployeeLocation).filter(EmployeeLocation.booking_id == booking["id"]).one()
    loc_row.recorded_at = datetime.now(timezone.utc) - timedelta(seconds=180)
    db_session.commit()

    stale_latest = client.get(f"/api/v1/location/bookings/{booking['id']}/latest", headers=_auth_header(customer))
    assert stale_latest.status_code == 200
    assert stale_latest.json()["is_stale"] is True

    # Stop sharing
    stop_resp = client.post(
        "/api/v1/location/employee/stop",
        json={"booking_id": booking["id"]},
        headers=_auth_header(emp_user),
    )
    assert stop_resp.status_code == 200

    # Complete booking -> employee can no longer share location
    client.patch(
        f"/api/v1/bookings/employee/{booking['id']}/status",
        json={"status": "in_progress"},
        headers=_auth_header(emp_user),
    )
    client.patch(
        f"/api/v1/bookings/employee/{booking['id']}/status",
        json={"status": "completed"},
        headers=_auth_header(emp_user),
    )
    post_complete = client.post(
        "/api/v1/location/employee/update",
        json={"booking_id": booking["id"], "latitude": 12.9784, "longitude": 77.6408},
        headers=_auth_header(emp_user),
    )
    assert post_complete.status_code == 400


def test_tracking_consent_and_unapproved_employee_enforcement(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919111100020", role="admin", full_name="Admin")
    customer = _create_user(db_session, "+919111100021", role="customer", full_name="Customer")
    service = _setup_service(client, admin, slug="consent-service")
    emp, emp_user = _setup_employee(client, admin, db_session, "+919111100022", "Mohan", approve=True)

    booking = _create_paid_assigned_accepted_booking(
        client, admin, customer, emp, emp_user, service, tracking_consent=False
    )

    # Consent disabled blocks both employee update and customer latest view
    emp_upd = client.post(
        "/api/v1/location/employee/update",
        json={"booking_id": booking["id"], "latitude": 12.9716, "longitude": 77.5946},
        headers=_auth_header(emp_user),
    )
    assert emp_upd.status_code == 403

    cust_latest = client.get(f"/api/v1/location/bookings/{booking['id']}/latest", headers=_auth_header(customer))
    assert cust_latest.status_code == 403

    # Revoke employee approval -> blocked even if consent were true
    client.patch(
        f"/api/v1/employees/{emp['id']}/verification",
        json={"verification_status": "rejected", "verification_notes": "Doc expired"},
        headers=_auth_header(admin),
    )
    emp_upd_unapproved = client.post(
        "/api/v1/location/employee/update",
        json={"booking_id": booking["id"], "latitude": 12.9716, "longitude": 77.5946},
        headers=_auth_header(emp_user),
    )
    assert emp_upd_unapproved.status_code == 403


def test_websocket_live_tracking_broadcast_and_auth(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919111100030", role="admin", full_name="Admin")
    customer = _create_user(db_session, "+919111100031", role="customer", full_name="Customer")
    other_customer = _create_user(db_session, "+919111100032", role="customer", full_name="Intruder")
    service = _setup_service(client, admin, slug="ws-service")
    emp, emp_user = _setup_employee(client, admin, db_session, "+919111100033", "Kiran")

    booking = _create_paid_assigned_accepted_booking(
        client, admin, customer, emp, emp_user, service, tracking_consent=True
    )

    # Unauthorized customer rejected over WS
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect(f"/api/v1/location/ws/customer/{booking['id']}") as bad_ws:
            bad_ws.send_json({"type": "auth", "token": create_access_token(other_customer.id, other_customer.role)})
            err_msg = bad_ws.receive_json()
            assert err_msg["type"] == "error"
            bad_ws.receive_json()
    assert exc_info.value.code == 4403

    # Authorized customer + employee WS exchange
    with client.websocket_connect(f"/api/v1/location/ws/customer/{booking['id']}") as cust_ws:
        cust_ws.send_json({"type": "auth", "token": create_access_token(customer.id, customer.role)})
        snapshot = cust_ws.receive_json()
        assert snapshot["type"] == "location_snapshot"
        assert snapshot["booking_id"] == booking["id"]

        cust_ws.send_json({"type": "ping"})
        assert cust_ws.receive_json()["type"] == "pong"

        with client.websocket_connect("/api/v1/location/ws/employee") as emp_ws:
            emp_ws.send_json({"type": "auth", "token": create_access_token(emp_user.id, emp_user.role)})
            auth_ok = emp_ws.receive_json()
            assert auth_ok["type"] == "authenticated"

            emp_ws.send_json(
                {
                    "type": "location",
                    "booking_id": booking["id"],
                    "latitude": 12.9745,
                    "longitude": 77.6123,
                    "accuracy": 14.0,
                }
            )
            ack = emp_ws.receive_json()
            assert ack["type"] == "ack"

            broadcast = cust_ws.receive_json()
            assert broadcast["type"] == "location_update"
            assert broadcast["booking_id"] == booking["id"]
            assert broadcast["latitude"] == pytest.approx(12.9745, abs=1e-4)

            emp_ws.send_json({"type": "stop", "booking_id": booking["id"]})
            stop_ack = emp_ws.receive_json()
            assert stop_ack["type"] == "stopped"

            stop_broadcast = cust_ws.receive_json()
            assert stop_broadcast["type"] == "sharing_stopped"
            assert stop_broadcast["tracking_active"] is False


def test_employee_self_claim_job_and_geofence_arrival_notification(client: TestClient, db_session: Session):
    admin = _create_user(db_session, "+919111100040", role="admin", full_name="Admin")
    customer = _create_user(db_session, "+919111100041", role="customer", full_name="Customer")
    service = _setup_service(client, admin, slug="claim-notify-service")
    _, emp1_user = _setup_employee(client, admin, db_session, "+919111100042", "Arjun")
    _, emp2_user = _setup_employee(client, admin, db_session, "+919111100043", "Vikram")

    # Customer creates & pays booking -> status = confirmed (open job)
    b_resp = client.post(
        "/api/v1/bookings",
        json={
            "service_id": service["id"],
            "scheduled_date": (date.today() + timedelta(days=1)).isoformat(),
            "scheduled_start_time": "10:00:00",
            "scheduled_end_time": "12:00:00",
            "address_line": "100 Feet Road, Indiranagar",
            "city": "Bengaluru",
            "state": "Karnataka",
            "pincode": "560038",
            "latitude": "12.978400",
            "longitude": "77.640800",
            "location_source": "map_click",
            "tracking_consent": True,
        },
        headers=_auth_header(customer),
    )
    assert b_resp.status_code == 201
    booking = b_resp.json()

    initiated = client.post(
        "/api/v1/payments/initiate",
        json={"booking_id": booking["id"], "payment_method": "upi"},
        headers=_auth_header(customer),
    ).json()
    client.post(f"/api/v1/payments/{initiated['id']}/verify", json={}, headers=_auth_header(customer))

    # Approved employee sees confirmed booking in available jobs and claims it
    avail = client.get("/api/v1/bookings/employee/available", headers=_auth_header(emp1_user))
    assert avail.status_code == 200
    assert any(item["id"] == booking["id"] for item in avail.json()["items"])

    claim1 = client.post(f"/api/v1/bookings/employee/{booking['id']}/claim", headers=_auth_header(emp1_user))
    assert claim1.status_code == 200
    assert claim1.json()["status"] == "accepted"

    # Second employee cannot claim already-claimed job
    claim2 = client.post(f"/api/v1/bookings/employee/{booking['id']}/claim", headers=_auth_header(emp2_user))
    assert claim2.status_code == 409

    # Employee sends location near destination (within 150m) -> triggers partner_arrived notification + WS event
    with client.websocket_connect(f"/api/v1/location/ws/customer/{booking['id']}") as cust_ws:
        cust_ws.send_json({"type": "auth", "token": create_access_token(customer.id, customer.role)})
        cust_ws.receive_json()  # initial snapshot

        upd = client.post(
            "/api/v1/location/employee/update",
            json={
                "booking_id": booking["id"],
                "latitude": 12.978450,
                "longitude": 77.640820,
                "accuracy": 10.0,
            },
            headers=_auth_header(emp1_user),
        )
        assert upd.status_code == 200

        frame1 = cust_ws.receive_json()
        frame2 = cust_ws.receive_json()
        assert {frame1["type"], frame2["type"]} == {"location_update", "partner_arrived"}

    # Customer sees unread partner_arrived notification and marks it read
    notifs = client.get("/api/v1/notifications/my", headers=_auth_header(customer))
    assert notifs.status_code == 200
    data = notifs.json()
    arrived = [n for n in data["items"] if n["notification_type"] == "partner_arrived"]
    assert len(arrived) == 1
    assert data["unread_count"] >= 1

    read_resp = client.patch(f"/api/v1/notifications/{arrived[0]['id']}/read", headers=_auth_header(customer))
    assert read_resp.status_code == 200
    assert read_resp.json()["is_read"] is True
