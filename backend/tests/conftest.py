import os
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "test-jwt-secret-key-at-least-32-bytes-long")
os.environ.setdefault("OTP_SECRET", "test-otp-secret-key-at-least-32-bytes-long")
os.environ.setdefault("DEV_MODE", "true")

import app.main as main_module
import app.modules.audit.models  # noqa: F401
import app.modules.auth.models  # noqa: F401
import app.modules.bookings.models  # noqa: F401
import app.modules.employee_applications.models  # noqa: F401
import app.modules.employees.models  # noqa: F401
import app.modules.location.models  # noqa: F401
import app.modules.notifications.models  # noqa: F401
import app.modules.organizations.models  # noqa: F401
import app.modules.payments.models  # noqa: F401
import app.modules.services.models  # noqa: F401
import app.modules.storage.models  # noqa: F401
from app.core.config import settings
from app.core.database import Base, get_db
from app.core.security import otp_rate_limiter
from app.infrastructure.storage.exceptions import StorageObjectNotFoundError
from app.infrastructure.storage.storage_service import StorageService
from app.main import app


TEST_DATABASE_URL = "sqlite+pysqlite:///:memory:"

test_engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)


@event.listens_for(test_engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


TestingSessionLocal = sessionmaker(
    bind=test_engine,
    autoflush=False,
    autocommit=False,
)


class InMemoryStorageService(StorageService):
    """Isolated in-memory object store for deterministic MinIO tests."""

    def __init__(self) -> None:
        self.buckets: dict[str, dict[str, tuple[bytes, str]]] = {"sevya-test-bucket": {}}

    def upload_bytes(
        self,
        object_key: str,
        content: bytes,
        content_type: str,
        bucket_name: str | None = None,
    ) -> str:
        bucket = bucket_name or "sevya-test-bucket"
        self.buckets.setdefault(bucket, {})[object_key] = (content, content_type)
        return bucket

    def download_bytes(self, object_key: str, bucket_name: str | None = None) -> tuple[bytes, str]:
        bucket = bucket_name or "sevya-test-bucket"
        item = self.buckets.get(bucket, {}).get(object_key)
        if not item:
            raise StorageObjectNotFoundError("Requested object not found in storage")
        return item

    def delete_object(self, object_key: str, bucket_name: str | None = None) -> None:
        bucket = bucket_name or "sevya-test-bucket"
        self.buckets.get(bucket, {}).pop(object_key, None)

    def object_exists(self, object_key: str, bucket_name: str | None = None) -> bool:
        bucket = bucket_name or "sevya-test-bucket"
        return object_key in self.buckets.get(bucket, {})

    def generate_presigned_download_url(
        self,
        object_key: str,
        expires_seconds: int | None = None,
        bucket_name: str | None = None,
    ) -> str:
        bucket = bucket_name or "sevya-test-bucket"
        if not self.object_exists(object_key, bucket):
            raise StorageObjectNotFoundError("Requested object not found in storage")
        expiry = expires_seconds or settings.MINIO_PRESIGNED_URL_EXPIRY
        return f"http://localhost:9000/{bucket}/{object_key}?X-Amz-Expires={expiry}"


@pytest.fixture()
def in_memory_storage() -> InMemoryStorageService:
    return InMemoryStorageService()


@pytest.fixture(autouse=True)
def reset_database_and_rate_limiter(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
    in_memory_storage: InMemoryStorageService,
) -> Generator[None, None, None]:
    """Create fresh isolated tables per test and never touch dev/prod PostgreSQL."""
    monkeypatch.setattr(main_module, "engine", test_engine)
    monkeypatch.setattr(settings, "DOCUMENT_STORAGE_DIR", str(tmp_path / "employee_documents"))
    monkeypatch.setattr(
        "app.modules.storage.service.get_storage_service",
        lambda: in_memory_storage,
    )
    otp_rate_limiter.reset()
    Base.metadata.drop_all(bind=test_engine)
    Base.metadata.create_all(bind=test_engine)
    yield
    Base.metadata.drop_all(bind=test_engine)
    otp_rate_limiter.reset()


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    def override_get_db() -> Generator[Session, None, None]:
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
