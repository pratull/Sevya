from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    APP_NAME: str = "Sevya API"
    API_V1_PREFIX: str = "/api/v1"

    DATABASE_URL: str

    SECRET_KEY: str
    OTP_SECRET: str
    ALGORITHM: str = "HS256"

    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    OTP_EXPIRE_MINUTES: int = 5
    OTP_MAX_ATTEMPTS: int = 5
    OTP_RATE_LIMIT_MAX_REQUESTS: int = 5
    OTP_RATE_LIMIT_WINDOW_SECONDS: int = 60
    OTP_VERIFY_RATE_LIMIT_MAX_ATTEMPTS: int = 10
    OTP_VERIFY_RATE_LIMIT_WINDOW_SECONDS: int = 60

    # Enable only for local development.
    DEV_MODE: bool = False
    CORS_ORIGINS: list[str] = ["*"]

    DOCUMENT_STORAGE_DIR: str = str(BASE_DIR / "storage" / "employee_documents")
    MAX_DOCUMENT_SIZE_BYTES: int = 5 * 1024 * 1024
    ALLOWED_DOCUMENT_EXTENSIONS: list[str] = [".pdf", ".jpg", ".jpeg", ".png", ".webp"]
    ALLOWED_DOCUMENT_CONTENT_TYPES: list[str] = [
        "application/pdf",
        "image/jpeg",
        "image/png",
        "image/webp",
    ]

    MINIO_ENDPOINT: str = "localhost:9000"
    MINIO_PUBLIC_ENDPOINT: str | None = None
    MINIO_ACCESS_KEY: str = ""
    MINIO_SECRET_KEY: str = ""
    MINIO_BUCKET: str = "sevya-private"
    MINIO_SECURE: bool = False
    MINIO_REGION: str = "us-east-1"
    MINIO_PRESIGNED_URL_EXPIRY: int = 300

    MAP_TILE_URL: str = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}"
    MAP_ATTRIBUTION: str = "Tiles &copy; Esri &mdash; Source: Esri, OpenStreetMap contributors"
    GEOCODING_PROVIDER: str = "nominatim"
    GEOCODING_BASE_URL: str = "https://nominatim.openstreetmap.org"
    GEOCODING_USER_AGENT: str = "SevyaCarePlatform/1.0 (support@sevya.in)"
    GEOCODING_LANGUAGE: str = "en"
    ROUTING_PROVIDER: str = "osrm"
    ROUTING_BASE_URL: str = "https://router.project-osrm.org"
    LOCATION_MIN_UPDATE_INTERVAL_SECONDS: int = 5
    LOCATION_MIN_MOVEMENT_METERS: float = 10.0
    LOCATION_MAX_ACCURACY_METERS: float = 150.0
    LOCATION_STALE_AFTER_SECONDS: int = 60
    LOCATION_ARRIVAL_RADIUS_METERS: float = 150.0

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        extra="ignore",
    )


settings = Settings()