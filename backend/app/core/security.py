import hashlib
import hmac
import secrets
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from threading import Lock

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import settings


password_context = CryptContext(
    schemes=["bcrypt"],
    deprecated="auto",
)


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter."""

    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check_and_record(
        self,
        key: str,
        max_requests: int,
        window_seconds: int,
        now_ts: float | None = None,
    ) -> bool:
        """Record an event if under limit; return True if allowed, False if rate-limited."""
        current = now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp()
        cutoff = current - window_seconds

        with self._lock:
            bucket = self._events[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= max_requests:
                return False

            bucket.append(current)
            return True

    def reset(self) -> None:
        with self._lock:
            self._events.clear()


otp_rate_limiter = SlidingWindowRateLimiter()


def generate_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_otp(otp: str) -> str:
    """Compute keyed HMAC-SHA256 hash of a 6-digit OTP using OTP_SECRET."""
    return hmac.new(
        settings.OTP_SECRET.encode("utf-8"),
        otp.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def verify_otp_hash(otp: str, otp_hash: str) -> bool:
    """Constant-time verification of an OTP against its keyed HMAC-SHA256 hash."""
    return hmac.compare_digest(hash_otp(otp), otp_hash)


def hash_value(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def verify_hash(value: str, hashed_value: str) -> bool:
    return secrets.compare_digest(
        hash_value(value),
        hashed_value,
    )


def create_access_token(user_id: str, role: str) -> str:
    now = datetime.now(timezone.utc)

    payload = {
        "sub": user_id,
        "role": role,
        "type": "access",
        "iat": now,
        "exp": now + timedelta(
            minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
        ),
    }

    return jwt.encode(
        payload,
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )


def create_refresh_token(user_id: str) -> str:
    now = datetime.now(timezone.utc)

    payload = {
        "sub": user_id,
        "type": "refresh",
        "iat": now,
        "exp": now + timedelta(
            days=settings.REFRESH_TOKEN_EXPIRE_DAYS
        ),
        "jti": secrets.token_urlsafe(24),
    }

    return jwt.encode(
        payload,
        settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )


def decode_token(token: str) -> dict:
    """Decode and validate a JWT signature and claims; raises JWTError on failure."""
    return jwt.decode(
        token,
        settings.SECRET_KEY,
        algorithms=[settings.ALGORITHM],
    )


__all__ = [
    "JWTError",
    "SlidingWindowRateLimiter",
    "create_access_token",
    "create_refresh_token",
    "decode_token",
    "generate_otp",
    "hash_otp",
    "hash_value",
    "otp_rate_limiter",
    "password_context",
    "verify_hash",
    "verify_otp_hash",
]