from functools import lru_cache

from minio import Minio
from minio.error import S3Error

from app.core.config import settings
from app.infrastructure.storage.exceptions import StorageUnavailableError


class MinioClientManager:
    """Manages reusable MinIO SDK clients for internal operations and browser presigning."""

    def __init__(self) -> None:
        self._client: Minio | None = None
        self._presign_client: Minio | None = None

    def get_client(self) -> Minio:
        if self._client is None:
            if not settings.MINIO_ACCESS_KEY or not settings.MINIO_SECRET_KEY:
                raise StorageUnavailableError("MinIO credentials are not configured")
            self._client = Minio(
                endpoint=settings.MINIO_ENDPOINT,
                access_key=settings.MINIO_ACCESS_KEY,
                secret_key=settings.MINIO_SECRET_KEY,
                secure=settings.MINIO_SECURE,
                region=settings.MINIO_REGION,
            )
        return self._client

    def get_presign_client(self) -> Minio:
        public_ep = settings.MINIO_PUBLIC_ENDPOINT or settings.MINIO_ENDPOINT
        if public_ep == settings.MINIO_ENDPOINT:
            return self.get_client()
        if self._presign_client is None:
            if not settings.MINIO_ACCESS_KEY or not settings.MINIO_SECRET_KEY:
                raise StorageUnavailableError("MinIO credentials are not configured")
            self._presign_client = Minio(
                endpoint=public_ep,
                access_key=settings.MINIO_ACCESS_KEY,
                secret_key=settings.MINIO_SECRET_KEY,
                secure=settings.MINIO_SECURE,
                region=settings.MINIO_REGION,
            )
        return self._presign_client

    def ensure_bucket_exists(self, bucket_name: str | None = None) -> str:
        bucket = bucket_name or settings.MINIO_BUCKET
        client = self.get_client()
        try:
            if not client.bucket_exists(bucket):
                client.make_bucket(bucket, location=settings.MINIO_REGION)
            return bucket
        except (S3Error, Exception) as exc:
            raise StorageUnavailableError(f"Unable to connect to MinIO storage: {exc}") from exc

    def check_connectivity(self) -> bool:
        self.ensure_bucket_exists()
        return True


@lru_cache(maxsize=1)
def get_minio_manager() -> MinioClientManager:
    return MinioClientManager()
