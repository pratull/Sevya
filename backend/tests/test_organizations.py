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


def test_organization_onboarding_agent_assignment_from_to_and_live_tracking(
    client: TestClient,
    db_session: Session,
):
    superadmin = _create_user(db_session, "+919700000001", role="admin", full_name="Superadmin")
    customer = _create_user(db_session, "+919700000002", role="customer", full_name="Anand")

    # Non-admin cannot create organization
    assert (
        client.post(
            "/api/v1/organizations",
            json={
                "name": "CareFirst Agency",
                "contact_person": "Ravi",
                "contact_mobile": "+919700000010",
            },
            headers=_auth_header(customer),
        ).status_code
        == 403
    )

    # Superadmin creates Org 1 & Org 2
    org1_resp = client.post(
        "/api/v1/organizations",
        json={
            "name": "CareFirst Agency",
            "registration_number": "REG-CF-001",
            "contact_person": "Ravi Menon",
            "contact_mobile": "+919700000010",
            "city": "Kochi",
            "state": "Kerala",
            "pincode": "682001",
        },
        headers=_auth_header(superadmin),
    )
    assert org1_resp.status_code == 201
    org1 = org1_resp.json()
    org1_owner = db_session.get(User, org1["owner_user_id"])
    assert org1_owner is not None
    assert org1_owner.role in {"organization", "organization_admin"}

    org2 = client.post(
        "/api/v1/organizations",
        json={
            "name": "SilverCare Partners",
            "contact_person": "Meera",
            "contact_mobile": "+919700000011",
        },
        headers=_auth_header(superadmin),
    ).json()
    org2_owner = db_session.get(User, org2["owner_user_id"])
    assert org2_owner is not None

    # Org 1 onboards its own agent
    agent_resp = client.post(
        "/api/v1/organizations/me/employees",
        json={
            "mobile_number": "+919700000020",
            "full_name": "Suresh Driver",
            "designation": "Hospital Driver Companion",
            "date_of_joining": "2026-11-01",
            "employment_type": "full_time",
        },
        headers=_auth_header(org1_owner),
    )
    assert agent_resp.status_code == 201
    agent = agent_resp.json()
    assert agent["verification_status"] == "pending"
    # Superadmin verifies & activates agent availability
    client.patch(
        f"/api/v1/employees/{agent['id']}/verification",
        json={"verification_status": "approved"},
        headers=_auth_header(superadmin),
    )
    client.patch(
        f"/api/v1/employees/{agent['id']}",
        json={"is_available": True},
        headers=_auth_header(superadmin),
    )
    agent_user = db_session.get(User, agent["user_id"])
    assert agent_user is not None

    # Org 2 cannot see Org 1's agents
    org2_agents = client.get("/api/v1/organizations/me/employees", headers=_auth_header(org2_owner)).json()
    assert org2_agents["total"] == 0

    # Superadmin creates service; Customer creates From (Home) -> To (Hospital) booking and pays
    svc = client.post(
        "/api/v1/services",
        json={
            "name": "Hospital Appointment & Assistance",
            "slug": "org-hospital-assist",
            "short_description": "Door-to-hospital companion with driver.",
            "description": "Full visit support.",
            "category": "Hospital Assistance",
            "base_price": "999.00",
            "estimated_duration_minutes": 180,
            "includes_driver": True,
            "requires_live_tracking": True,
        },
        headers=_auth_header(superadmin),
    ).json()

    booking_resp = client.post(
        "/api/v1/bookings",
        json={
            "service_id": svc["id"],
            "scheduled_date": (date.today() + timedelta(days=1)).isoformat(),
            "scheduled_start_time": "09:30:00",
            "scheduled_end_time": "12:30:00",
            "address_line": "12 MG Road, Ernakulam",
            "city": "Kochi",
            "state": "Kerala",
            "pincode": "682016",
            "latitude": "9.967400",
            "longitude": "76.286900",
            "destination_name": "Aster Medcity Hospital",
            "destination_address": "Kuttisahib Road, Cheranalloor",
            "destination_city": "Kochi",
            "destination_state": "Kerala",
            "destination_pincode": "682027",
            "destination_latitude": "10.044200",
            "destination_longitude": "76.277500",
            "service_details": {"hospital_name": "Aster Medcity", "visit_type": "Regular Checkup"},
            "tracking_consent": True,
        },
        headers=_auth_header(customer),
    )
    assert booking_resp.status_code == 201
    booking = booking_resp.json()
    assert booking["destination_name"] == "Aster Medcity Hospital"
    assert float(booking["destination_latitude"]) == 10.0442

    initiated = client.post(
        "/api/v1/payments/initiate",
        json={"booking_id": booking["id"], "payment_method": "upi"},
        headers=_auth_header(customer),
    ).json()
    client.post(f"/api/v1/payments/{initiated['id']}/verify", json={}, headers=_auth_header(customer))

    # Org 1 sees open booking & assigns its agent; Org 2 cannot assign Org 1's agent
    open_jobs = client.get("/api/v1/organizations/me/available-bookings", headers=_auth_header(org1_owner)).json()
    assert any(b["id"] == booking["id"] for b in open_jobs["items"])

    assert (
        client.post(
            f"/api/v1/organizations/me/bookings/{booking['id']}/assign",
            json={"employee_id": agent["id"]},
            headers=_auth_header(org2_owner),
        ).status_code
        == 403
    )

    assigned = client.post(
        f"/api/v1/organizations/me/bookings/{booking['id']}/assign",
        json={"employee_id": agent["id"]},
        headers=_auth_header(org1_owner),
    )
    assert assigned.status_code == 200
    assert assigned.json()["organization_id"] == org1["id"]

    # Agent accepts & shares live GPS; Org 1 sees agent location, Org 2 is denied
    client.patch(
        f"/api/v1/bookings/employee/{booking['id']}/response",
        json={"employee_response_status": "accepted"},
        headers=_auth_header(agent_user),
    )
    client.post(
        "/api/v1/location/employee/update",
        json={"booking_id": booking["id"], "latitude": 9.9816, "longitude": 76.2999, "accuracy": 15.0},
        headers=_auth_header(agent_user),
    )

    fleet = client.get("/api/v1/organizations/me/agent-locations", headers=_auth_header(org1_owner))
    assert fleet.status_code == 200
    assert len(fleet.json()["items"]) == 1
    assert fleet.json()["items"][0]["agent_latitude"] == 9.9816
    assert fleet.json()["items"][0]["destination_name"] == "Aster Medcity Hospital"

    assert (
        client.get(f"/api/v1/location/bookings/{booking['id']}/latest", headers=_auth_header(org1_owner)).status_code
        == 200
    )
    assert (
        client.get(f"/api/v1/location/bookings/{booking['id']}/latest", headers=_auth_header(org2_owner)).status_code
        == 403
    )

    # Superadmin suspends Org 1 -> Org 1 portal blocked
    client.patch(
        f"/api/v1/organizations/{org1['id']}/status",
        json={"status": "suspended", "is_active": False},
        headers=_auth_header(superadmin),
    )
    assert client.get("/api/v1/organizations/me/employees", headers=_auth_header(org1_owner)).status_code == 403


def test_individual_agent_broadcast_and_parent_org_notification_on_claim(
    client: TestClient,
    db_session: Session,
):
    superadmin = _create_user(db_session, "+919710000001", role="admin", full_name="Superadmin")
    customer = _create_user(db_session, "+919710000002", role="customer", full_name="Sita")

    org_a = client.post(
        "/api/v1/organizations",
        json={
            "name": "Org A Care",
            "license_number": "LIC-A-001",
            "registration_number": "REG-A-001",
            "tax_id": "GSTIN-A-001",
            "contact_person": "Manager A",
            "contact_mobile": "+919710000010",
        },
        headers=_auth_header(superadmin),
    ).json()
    org_a_owner = db_session.get(User, org_a["owner_user_id"])

    org_b = client.post(
        "/api/v1/organizations",
        json={
            "name": "Org B Care",
            "license_number": "LIC-B-001",
            "contact_person": "Manager B",
            "contact_mobile": "+919710000011",
        },
        headers=_auth_header(superadmin),
    ).json()
    org_b_owner = db_session.get(User, org_b["owner_user_id"])
    assert org_a["license_number"] == "LIC-A-001"
    assert org_a["tax_id"] == "GSTIN-A-001"

    agent_a = client.post(
        "/api/v1/organizations/me/employees",
        json={
            "mobile_number": "+919710000020",
            "full_name": "Agent One",
            "designation": "Care Driver",
            "date_of_joining": "2026-11-01",
            "employment_type": "full_time",
        },
        headers=_auth_header(org_a_owner),
    ).json()
    agent_b = client.post(
        "/api/v1/organizations/me/employees",
        json={
            "mobile_number": "+919710000021",
            "full_name": "Agent Two",
            "designation": "Care Nurse",
            "date_of_joining": "2026-11-01",
            "employment_type": "full_time",
        },
        headers=_auth_header(org_b_owner),
    ).json()
    for ag in (agent_a, agent_b):
        client.patch(
            f"/api/v1/employees/{ag['id']}/verification",
            json={"verification_status": "approved"},
            headers=_auth_header(superadmin),
        )
        client.patch(
            f"/api/v1/employees/{ag['id']}",
            json={"is_available": True},
            headers=_auth_header(superadmin),
        )
    agent_a_user = db_session.get(User, agent_a["user_id"])
    agent_b_user = db_session.get(User, agent_b["user_id"])

    svc = client.post(
        "/api/v1/services",
        json={
            "name": "Diagnostic Visit Support",
            "slug": "broadcast-diag",
            "short_description": "Lab visit support.",
            "description": "Full diagnostic support.",
            "category": "Diagnostic Support",
            "base_price": "849.00",
            "estimated_duration_minutes": 150,
            "includes_driver": True,
        },
        headers=_auth_header(superadmin),
    ).json()

    booking = client.post(
        "/api/v1/bookings",
        json={
            "service_id": svc["id"],
            "scheduled_date": (date.today() + timedelta(days=1)).isoformat(),
            "scheduled_start_time": "10:00:00",
            "address_line": "100 MG Road",
            "city": "Bengaluru",
            "state": "Karnataka",
            "pincode": "560001",
        },
        headers=_auth_header(customer),
    ).json()

    initiated = client.post(
        "/api/v1/payments/initiate",
        json={"booking_id": booking["id"], "payment_method": "upi"},
        headers=_auth_header(customer),
    ).json()
    client.post(f"/api/v1/payments/{initiated['id']}/verify", json={}, headers=_auth_header(customer))

    # Both Agent 1 (Org A) and Agent 2 (Org B) receive individual new_job_request notifications
    notifs_a = client.get("/api/v1/notifications/my", headers=_auth_header(agent_a_user)).json()
    notifs_b = client.get("/api/v1/notifications/my", headers=_auth_header(agent_b_user)).json()
    assert any(n["notification_type"] == "new_job_request" and n["booking_id"] == booking["id"] for n in notifs_a["items"])
    assert any(n["notification_type"] == "new_job_request" and n["booking_id"] == booking["id"] for n in notifs_b["items"])

    # Agent 1 (under Org A) claims the job -> Org A gets org_agent_claimed_job notification, Org B does not
    claim_resp = client.post(f"/api/v1/bookings/employee/{booking['id']}/claim", headers=_auth_header(agent_a_user))
    assert claim_resp.status_code == 200

    org_a_notifs = client.get("/api/v1/notifications/my", headers=_auth_header(org_a_owner)).json()
    org_b_notifs = client.get("/api/v1/notifications/my", headers=_auth_header(org_b_owner)).json()
    assert any(n["notification_type"] == "org_agent_claimed_job" and n["booking_id"] == booking["id"] for n in org_a_notifs["items"])
    assert not any(n["notification_type"] == "org_agent_claimed_job" and n["booking_id"] == booking["id"] for n in org_b_notifs["items"])

    # Superadmin inspects Org A details & sees Agent 1 under Org A
    details = client.get(f"/api/v1/organizations/{org_a['id']}/details", headers=_auth_header(superadmin))
    assert details.status_code == 200
    det_data = details.json()
    assert det_data["organization"]["license_number"] == "LIC-A-001"
    assert det_data["total_employees"] == 1
    assert det_data["employees"][0]["employee_code"] == agent_a["employee_code"]


def test_organization_apply_financial_ledger_settlements_and_reports(
    client: TestClient,
    db_session: Session,
):
    superadmin = _create_user(db_session, "+919720000001", role="admin", full_name="Superadmin")
    customer = _create_user(db_session, "+919720000002", role="customer", full_name="Ramesh")

    # Public org application starts as submitted & inactive
    apply_resp = client.post(
        "/api/v1/organizations/apply",
        json={
            "name": "SevaCare Bureau",
            "organization_type": "nursing_bureau",
            "license_number": "LIC-SC-777",
            "contact_person": "Neha",
            "contact_mobile": "+919720000010",
            "terms_accepted": True,
        },
    )
    assert apply_resp.status_code == 201
    org = apply_resp.json()
    assert org["status"] == "submitted"
    org_owner = db_session.get(User, org["owner_user_id"])
    assert org_owner is not None

    # Unapproved org cannot onboard employees
    assert (
        client.post(
            "/api/v1/organizations/me/employees",
            json={
                "mobile_number": "+919720000020",
                "full_name": "Nurse One",
                "designation": "Home Nurse",
                "date_of_joining": "2026-11-01",
                "employment_type": "full_time",
            },
            headers=_auth_header(org_owner),
        ).status_code
        == 403
    )

    # Superadmin approves org and configures 10% commission / 75% employee share
    assert (
        client.patch(
            f"/api/v1/organizations/{org['id']}/status",
            json={"status": "approved", "admin_remarks": "Verified license"},
            headers=_auth_header(superadmin),
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/organizations/admin/{org['id']}/financial-config",
            json={"commission_rate_percent": "10.00", "employee_share_percent": "75.00"},
            headers=_auth_header(superadmin),
        ).status_code
        == 200
    )

    # Org onboards agent -> cannot convert existing customer
    assert (
        client.post(
            "/api/v1/organizations/me/employees",
            json={
                "mobile_number": "+919720000002",
                "full_name": "Ramesh",
                "designation": "Agent",
                "date_of_joining": "2026-11-01",
                "employment_type": "full_time",
            },
            headers=_auth_header(org_owner),
        ).status_code
        == 400
    )

    emp = client.post(
        "/api/v1/organizations/me/employees",
        json={
            "mobile_number": "+919720000020",
            "full_name": "Nurse One",
            "designation": "Home Nurse",
            "date_of_joining": "2026-11-01",
            "employment_type": "full_time",
        },
        headers=_auth_header(org_owner),
    ).json()
    emp_user = db_session.get(User, emp["user_id"])

    # Platform admin approves employee verification
    client.patch(
        f"/api/v1/employees/{emp['id']}/verification",
        json={"verification_status": "approved"},
        headers=_auth_header(superadmin),
    )
    client.patch(f"/api/v1/employees/{emp['id']}", json={"is_available": True}, headers=_auth_header(superadmin))

    # Create service, booking, assign, accept, start, complete -> creates ledger entry
    svc = client.post(
        "/api/v1/services",
        json={
            "name": "Home Nurse Care",
            "slug": "org-ledger-nurse",
            "short_description": "Nursing support.",
            "description": "Full nursing.",
            "category": "Home Nurse Service",
            "base_price": "1000.00",
            "estimated_duration_minutes": 480,
        },
        headers=_auth_header(superadmin),
    ).json()
    booking = client.post(
        "/api/v1/bookings",
        json={
            "service_id": svc["id"],
            "scheduled_date": (date.today() + timedelta(days=1)).isoformat(),
            "scheduled_start_time": "08:00:00",
            "address_line": "10 Residency Road",
            "city": "Bengaluru",
            "state": "Karnataka",
            "pincode": "560025",
        },
        headers=_auth_header(customer),
    ).json()
    client.patch(f"/api/v1/bookings/admin/{booking['id']}/status", json={"status": "confirmed"}, headers=_auth_header(superadmin))
    client.post(f"/api/v1/organizations/me/bookings/{booking['id']}/assign", json={"employee_id": emp["id"]}, headers=_auth_header(org_owner))
    client.patch(f"/api/v1/bookings/employee/{booking['id']}/response", json={"employee_response_status": "accepted"}, headers=_auth_header(emp_user))
    client.patch(f"/api/v1/bookings/employee/{booking['id']}/status", json={"status": "in_progress"}, headers=_auth_header(emp_user))
    client.patch(f"/api/v1/bookings/employee/{booking['id']}/status", json={"status": "completed"}, headers=_auth_header(emp_user))

    # Verify ledger split (10% commission = 100, 75% employee = 750, 15% org = 150)
    earnings = client.get("/api/v1/organizations/me/earnings", headers=_auth_header(org_owner)).json()
    assert len(earnings) == 1
    assert earnings[0]["platform_commission_amount"] == "100.00"
    assert earnings[0]["employee_payable_amount"] == "750.00"
    assert earnings[0]["organization_share_amount"] == "150.00"

    # Org requests settlement, cannot mark paid itself (403)
    assert client.post("/api/v1/organizations/me/settlements/request", json={}, headers=_auth_header(org_owner)).status_code == 200
    assert (
        client.patch(
            f"/api/v1/organizations/admin/earnings/{earnings[0]['id']}/status",
            json={"status": "paid", "settlement_reference": "UTR-FAKE"},
            headers=_auth_header(org_owner),
        ).status_code
        == 403
    )

    # Superadmin marks settlement paid
    paid = client.patch(
        f"/api/v1/organizations/admin/earnings/{earnings[0]['id']}/status",
        json={"status": "paid", "settlement_reference": "UTR-998877"},
        headers=_auth_header(superadmin),
    )
    assert paid.status_code == 200
    assert paid.json()["status"] == "paid"

    # CSV export works
    csv_resp = client.get("/api/v1/organizations/me/reports?format=csv", headers=_auth_header(org_owner))
    assert csv_resp.status_code == 200
    assert "Employee Code" in csv_resp.text
