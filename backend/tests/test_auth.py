from datetime import datetime, timedelta, timezone

import pytest
from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.dependencies import require_roles
from app.core.security import create_access_token, decode_token, hash_otp, hash_value
from app.main import app
from app.modules.auth.models import OTPChallenge, RefreshSession, User


TEST_MOBILE = "+919876543210"


def _send_and_capture_otp(client: TestClient, capsys: pytest.CaptureFixture[str], mobile: str = TEST_MOBILE) -> str:
    response = client.post("/api/v1/auth/send-otp", json={"mobile_number": mobile})
    assert response.status_code == 200
    captured = capsys.readouterr().out
    prefix = f"[SEVYA DEV OTP] {mobile}: "
    lines = [line for line in captured.splitlines() if prefix in line]
    assert lines, f"Expected dev OTP output in stdout, got: {captured!r}"
    return lines[-1].split(prefix, 1)[1].strip()


def _authenticate(
    client: TestClient,
    capsys: pytest.CaptureFixture[str],
    mobile: str = TEST_MOBILE,
) -> dict:
    otp = _send_and_capture_otp(client, capsys, mobile=mobile)
    response = client.post(
        "/api/v1/auth/verify-otp",
        json={"mobile_number": mobile, "otp": otp},
    )
    assert response.status_code == 200
    return response.json()


def test_send_otp_successfully(
    client: TestClient,
    db_session: Session,
    capsys: pytest.CaptureFixture[str],
):
    otp = _send_and_capture_otp(client, capsys)
    assert len(otp) == 6
    assert otp.isdigit()

    challenge = db_session.scalar(
        select(OTPChallenge).where(OTPChallenge.mobile_number == TEST_MOBILE)
    )
    assert challenge is not None
    assert challenge.is_used is False
    assert challenge.attempts == 0
    # Keyed HMAC-SHA256 hash must differ from plain SHA-256 and match hash_otp.
    assert challenge.otp_hash == hash_otp(otp)
    assert challenge.otp_hash != hash_value(otp)


def test_send_otp_invalidates_previous_otp(
    client: TestClient,
    db_session: Session,
    capsys: pytest.CaptureFixture[str],
):
    first_otp = _send_and_capture_otp(client, capsys)
    second_otp = _send_and_capture_otp(client, capsys)

    if first_otp != second_otp:
        first_resp = client.post(
            "/api/v1/auth/verify-otp",
            json={"mobile_number": TEST_MOBILE, "otp": first_otp},
        )
        assert first_resp.status_code == 400

    challenges = db_session.scalars(
        select(OTPChallenge).where(OTPChallenge.mobile_number == TEST_MOBILE)
    ).all()
    assert len(challenges) == 2
    assert sum(1 for c in challenges if not c.is_used) <= 1


def test_register_new_customer_and_login_existing_user(
    client: TestClient,
    db_session: Session,
    capsys: pytest.CaptureFixture[str],
):
    # First OTP verification registers a new customer.
    first_login = _authenticate(client, capsys)
    assert first_login["token_type"] == "bearer"
    assert first_login["expires_in"] == settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    assert first_login["role"] == "customer"
    assert first_login["is_new_user"] is True
    assert first_login["user"]["mobile_number"] == TEST_MOBILE
    assert first_login["user"]["is_verified"] is True

    access_payload = decode_token(first_login["access_token"])
    assert access_payload["sub"] == first_login["user_id"]
    assert access_payload["role"] == "customer"
    assert access_payload["type"] == "access"

    refresh_payload = decode_token(first_login["refresh_token"])
    assert refresh_payload["sub"] == first_login["user_id"]
    assert refresh_payload["type"] == "refresh"

    session = db_session.scalar(
        select(RefreshSession).where(RefreshSession.user_id == first_login["user_id"])
    )
    assert session is not None
    assert session.token_hash == hash_value(first_login["refresh_token"])
    assert session.token_hash != first_login["refresh_token"]

    # Second OTP verification logs in the existing user.
    second_login = _authenticate(client, capsys)
    assert second_login["is_new_user"] is False
    assert second_login["user_id"] == first_login["user_id"]


def test_reject_incorrect_otp(
    client: TestClient,
    db_session: Session,
    capsys: pytest.CaptureFixture[str],
):
    otp = _send_and_capture_otp(client, capsys)
    wrong_otp = "000000" if otp != "000000" else "999999"

    response = client.post(
        "/api/v1/auth/verify-otp",
        json={"mobile_number": TEST_MOBILE, "otp": wrong_otp},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid OTP"

    challenge = db_session.scalar(
        select(OTPChallenge).where(OTPChallenge.mobile_number == TEST_MOBILE)
    )
    assert challenge is not None
    assert challenge.attempts == 1
    assert challenge.is_used is False


def test_reject_expired_otp(
    client: TestClient,
    db_session: Session,
    capsys: pytest.CaptureFixture[str],
):
    otp = _send_and_capture_otp(client, capsys)
    challenge = db_session.scalar(
        select(OTPChallenge).where(OTPChallenge.mobile_number == TEST_MOBILE)
    )
    assert challenge is not None
    challenge.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db_session.commit()

    response = client.post(
        "/api/v1/auth/verify-otp",
        json={"mobile_number": TEST_MOBILE, "otp": otp},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "OTP has expired"


def test_reject_reused_otp(
    client: TestClient,
    capsys: pytest.CaptureFixture[str],
):
    otp = _send_and_capture_otp(client, capsys)

    first = client.post(
        "/api/v1/auth/verify-otp",
        json={"mobile_number": TEST_MOBILE, "otp": otp},
    )
    assert first.status_code == 200

    second = client.post(
        "/api/v1/auth/verify-otp",
        json={"mobile_number": TEST_MOBILE, "otp": otp},
    )
    assert second.status_code == 400
    assert second.json()["detail"] == "OTP not found or already used"


def test_reject_otp_after_maximum_attempts(
    client: TestClient,
    capsys: pytest.CaptureFixture[str],
):
    otp = _send_and_capture_otp(client, capsys)
    wrong_otp = "000000" if otp != "000000" else "999999"

    for _ in range(settings.OTP_MAX_ATTEMPTS):
        resp = client.post(
            "/api/v1/auth/verify-otp",
            json={"mobile_number": TEST_MOBILE, "otp": wrong_otp},
        )
        assert resp.status_code == 400

    after_max = client.post(
        "/api/v1/auth/verify-otp",
        json={"mobile_number": TEST_MOBILE, "otp": otp},
    )
    assert after_max.status_code == 400


def test_otp_rate_limiting(
    client: TestClient,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(settings, "OTP_RATE_LIMIT_MAX_REQUESTS", 2)
    monkeypatch.setattr(settings, "OTP_VERIFY_RATE_LIMIT_MAX_ATTEMPTS", 2)

    _send_and_capture_otp(client, capsys)
    otp = _send_and_capture_otp(client, capsys)

    limited_send = client.post("/api/v1/auth/send-otp", json={"mobile_number": TEST_MOBILE})
    assert limited_send.status_code == 429

    wrong_otp = "000000" if otp != "000000" else "999999"
    assert client.post("/api/v1/auth/verify-otp", json={"mobile_number": TEST_MOBILE, "otp": wrong_otp}).status_code == 400
    assert client.post("/api/v1/auth/verify-otp", json={"mobile_number": TEST_MOBILE, "otp": wrong_otp}).status_code == 400
    limited_verify = client.post("/api/v1/auth/verify-otp", json={"mobile_number": TEST_MOBILE, "otp": wrong_otp})
    assert limited_verify.status_code == 429


def test_reject_invalid_and_expired_jwt(
    client: TestClient,
    capsys: pytest.CaptureFixture[str],
):
    data = _authenticate(client, capsys)

    assert client.get("/api/v1/users/me").status_code == 401
    assert client.get(
        "/api/v1/users/me",
        headers={"Authorization": "Bearer not-a-valid-jwt"},
    ).status_code == 401
    # Refresh tokens must not be accepted as access tokens.
    assert client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {data['refresh_token']}"},
    ).status_code == 401

    past = datetime.now(timezone.utc) - timedelta(minutes=5)
    expired_token = jwt.encode(
        {
            "sub": data["user_id"],
            "role": "customer",
            "type": "access",
            "iat": past - timedelta(minutes=15),
            "exp": past,
        },
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )
    assert client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    ).status_code == 401


def test_refresh_token_rotation_and_reuse_detection(
    client: TestClient,
    db_session: Session,
    capsys: pytest.CaptureFixture[str],
):
    data = _authenticate(client, capsys)
    old_refresh = data["refresh_token"]

    resp = client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})
    assert resp.status_code == 200
    refreshed = resp.json()
    assert refreshed["token_type"] == "bearer"
    assert refreshed["expires_in"] == settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    assert refreshed["refresh_token"] != old_refresh

    old_session = db_session.scalar(
        select(RefreshSession).where(RefreshSession.token_hash == hash_value(old_refresh))
    )
    new_session = db_session.scalar(
        select(RefreshSession).where(RefreshSession.token_hash == hash_value(refreshed["refresh_token"]))
    )
    assert old_session is not None and old_session.revoked is True
    assert new_session is not None and new_session.revoked is False

    # Reusing a revoked refresh token must fail and revoke all active sessions for that user.
    reused = client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})
    assert reused.status_code == 401

    followup = client.post("/api/v1/auth/refresh", json={"refresh_token": refreshed["refresh_token"]})
    assert followup.status_code == 401


def test_logout_revokes_refresh_token(
    client: TestClient,
    capsys: pytest.CaptureFixture[str],
):
    data = _authenticate(client, capsys)

    logout_resp = client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": data["refresh_token"]},
    )
    assert logout_resp.status_code == 200
    assert logout_resp.json()["message"] == "Logged out successfully"

    refresh_resp = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": data["refresh_token"]},
    )
    assert refresh_resp.status_code == 401


def test_reject_inactive_and_unverified_users(
    client: TestClient,
    db_session: Session,
    capsys: pytest.CaptureFixture[str],
):
    data = _authenticate(client, capsys)
    user = db_session.get(User, data["user_id"])
    assert user is not None

    user.is_verified = False
    db_session.commit()
    assert client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {data['access_token']}"},
    ).status_code == 403

    user.is_verified = True
    user.is_active = False
    db_session.commit()
    assert client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {data['access_token']}"},
    ).status_code == 403
    assert client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": data["refresh_token"]},
    ).status_code == 401

    otp = _send_and_capture_otp(client, capsys)
    assert client.post(
        "/api/v1/auth/verify-otp",
        json={"mobile_number": TEST_MOBILE, "otp": otp},
    ).status_code == 403


def test_require_roles_dependency(
    client: TestClient,
    db_session: Session,
):
    test_router = APIRouter()

    @test_router.get("/_test-admin-only")
    def admin_only_route(current_user: User = Depends(require_roles("admin", "employee"))):
        return {"id": current_user.id, "role": current_user.role}

    app.include_router(test_router)
    try:
        customer = User(mobile_number="+919876543211", role="customer", is_active=True, is_verified=True)
        admin = User(mobile_number="+919876543212", role="admin", is_active=True, is_verified=True)
        db_session.add_all([customer, admin])
        db_session.commit()

        customer_token = create_access_token(customer.id, customer.role)
        admin_token = create_access_token(admin.id, admin.role)

        assert (
            client.get(
                "/_test-admin-only",
                headers={"Authorization": f"Bearer {customer_token}"},
            ).status_code
            == 403
        )
        allowed_resp = client.get(
            "/_test-admin-only",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert allowed_resp.status_code == 200
        assert allowed_resp.json()["role"] == "admin"
    finally:
        app.router.routes = [r for r in app.router.routes if getattr(r, "path", None) != "/_test-admin-only"]
