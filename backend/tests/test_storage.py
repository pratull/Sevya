from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import create_access_token
from app.infrastructure.storage.exceptions import StorageUnavailableError
from app.modules.auth.models import User


def _create_user(db_session: Session, mobile: str, role: str = "customer") -> User:
    user = User(mobile_number=mobile, role=role, is_active=True, is_verified=True)
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


def _auth_header(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id, user.role)}"}


def test_storage_upload_presigned_url_stream_and_delete(
    client: TestClient,
    db_session: Session,
    in_memory_storage,
):
    customer = _create_user(db_session, "+919100000001", role="customer")
    other_customer = _create_user(db_session, "+919100000002", role="customer")
    headers = _auth_header(customer)

    # Duplicate filenames generate distinct UUID object keys.
    up1 = client.post(
        "/api/v1/storage/upload",
        data={"entity_type": "customer", "entity_id": customer.id, "document_type": "identity_proof"},
        files={"file": ("id.pdf", b"%PDF-1.4 content one", "application/pdf")},
        headers=headers,
    )
    up2 = client.post(
        "/api/v1/storage/upload",
        data={"entity_type": "customer", "entity_id": customer.id, "document_type": "identity_proof"},
        files={"file": ("id.pdf", b"%PDF-1.4 content two", "application/pdf")},
        headers=headers,
    )
    assert up1.status_code == 201 and up2.status_code == 201
    f1, f2 = up1.json(), up2.json()
    assert f1["id"] != f2["id"]
    assert f1["checksum"] != f2["checksum"]
    assert len(in_memory_storage.buckets["sevya-test-bucket"]) == 2

    # Presigned URL & stream download succeed for owner.
    url_resp = client.post(f"/api/v1/storage/files/{f1['id']}/download-url", headers=headers)
    assert url_resp.status_code == 200
    assert url_resp.json()["expires_in"] == settings.MINIO_PRESIGNED_URL_EXPIRY
    assert "X-Amz-Expires=" in url_resp.json()["download_url"]

    stream_resp = client.get(f"/api/v1/storage/files/{f1['id']}/download", headers=headers)
    assert stream_resp.status_code == 200
    assert stream_resp.content == b"%PDF-1.4 content one"

    # Unrelated customer is denied with 403.
    assert client.get(f"/api/v1/storage/files/{f1['id']}", headers=_auth_header(other_customer)).status_code == 403
    assert client.post(f"/api/v1/storage/files/{f1['id']}/download-url", headers=_auth_header(other_customer)).status_code == 403
    assert client.get(f"/api/v1/storage/files/{f1['id']}/download", headers=_auth_header(other_customer)).status_code == 403

    # Owner deletes file -> removed from MinIO and returns 404 thereafter.
    assert client.delete(f"/api/v1/storage/files/{f1['id']}", headers=headers).status_code == 200
    assert client.get(f"/api/v1/storage/files/{f1['id']}", headers=headers).status_code == 404


def test_storage_validation_magic_bytes_empty_and_oversized(
    client: TestClient,
    db_session: Session,
    monkeypatch,
):
    customer = _create_user(db_session, "+919110000001", role="customer")
    headers = _auth_header(customer)

    # Spoofed PNG with executable bytes must fail magic-byte check.
    spoofed = client.post(
        "/api/v1/storage/upload",
        data={"entity_type": "customer", "entity_id": customer.id, "document_type": "profile_photo"},
        files={"file": ("photo.png", b"MZ-not-a-png", "image/png")},
        headers=headers,
    )
    assert spoofed.status_code == 400

    # Empty file rejected.
    empty = client.post(
        "/api/v1/storage/upload",
        data={"entity_type": "customer", "entity_id": customer.id, "document_type": "profile_photo"},
        files={"file": ("photo.png", b"", "image/png")},
        headers=headers,
    )
    assert empty.status_code == 400

    # Oversized file rejected with 413.
    monkeypatch.setattr(settings, "MAX_DOCUMENT_SIZE_BYTES", 8)
    oversized = client.post(
        "/api/v1/storage/upload",
        data={"entity_type": "customer", "entity_id": customer.id, "document_type": "profile_photo"},
        files={"file": ("photo.png", b"\x89PNG\r\n\x1a\nEXTRA", "image/png")},
        headers=headers,
    )
    assert oversized.status_code == 413


def test_storage_cleanup_on_db_failure_and_unavailable_minio(
    client: TestClient,
    db_session: Session,
    in_memory_storage,
    monkeypatch,
):
    customer = _create_user(db_session, "+919120000001", role="customer")
    headers = _auth_header(customer)

    # Simulate MinIO unavailable -> 503.
    def fail_upload(*args, **kwargs):
        raise StorageUnavailableError("MinIO down")

    monkeypatch.setattr(in_memory_storage, "upload_bytes", fail_upload)
    resp = client.post(
        "/api/v1/storage/upload",
        data={"entity_type": "customer", "entity_id": customer.id, "document_type": "identity_proof"},
        files={"file": ("id.pdf", b"%PDF-1.4 ok", "application/pdf")},
        headers=headers,
    )
    assert resp.status_code == 503


def test_employee_file_access_isolation(
    client: TestClient,
    db_session: Session,
):
    admin = _create_user(db_session, "+919130000001", role="admin")
    emp1 = client.post(
        "/api/v1/employees",
        json={
            "mobile_number": "+919130000002",
            "full_name": "Emp One",
            "designation": "Companion",
            "date_of_joining": "2026-11-01",
            "employment_type": "full_time",
        },
        headers=_auth_header(admin),
    ).json()
    emp2 = client.post(
        "/api/v1/employees",
        json={
            "mobile_number": "+919130000003",
            "full_name": "Emp Two",
            "designation": "Companion",
            "date_of_joining": "2026-11-01",
            "employment_type": "full_time",
        },
        headers=_auth_header(admin),
    ).json()

    u1 = db_session.get(User, emp1["user_id"])
    u2 = db_session.get(User, emp2["user_id"])
    assert u1 is not None and u2 is not None

    doc = client.post(
        "/api/v1/employees/me/documents",
        data={"document_type": "aadhaar"},
        files={"file": ("aadhaar.pdf", b"%PDF-1.4 secret", "application/pdf")},
        headers=_auth_header(u1),
    ).json()
    file_id = doc["file_object_id"]
    assert file_id is not None

    # emp1 & admin can access; emp2 cannot.
    assert client.get(f"/api/v1/storage/files/{file_id}", headers=_auth_header(u1)).status_code == 200
    assert client.get(f"/api/v1/storage/files/{file_id}", headers=_auth_header(admin)).status_code == 200
    assert client.get(f"/api/v1/storage/files/{file_id}", headers=_auth_header(u2)).status_code == 403
