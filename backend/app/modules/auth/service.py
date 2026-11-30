from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import (
    JWTError,
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_otp,
    hash_otp,
    hash_value,
    otp_rate_limiter,
    verify_otp_hash,
)
from app.modules.auth.repository import AuthRepository


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


class AuthService:

    def __init__(self, db: Session):
        self.db = db
        self.repository = AuthRepository(db)

    def send_otp(self, mobile_number: str):
        allowed = otp_rate_limiter.check_and_record(
            key=f"send_otp:{mobile_number}",
            max_requests=settings.OTP_RATE_LIMIT_MAX_REQUESTS,
            window_seconds=settings.OTP_RATE_LIMIT_WINDOW_SECONDS,
        )
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many OTP requests. Please try again later.",
            )

        otp = generate_otp()

        expires_at = datetime.now(timezone.utc) + timedelta(
            minutes=settings.OTP_EXPIRE_MINUTES
        )

        self.repository.invalidate_previous_otps(mobile_number)

        self.repository.create_otp(
            mobile_number=mobile_number,
            otp_hash=hash_otp(otp),
            expires_at=expires_at,
        )

        # Replace this with an SMS provider integration.
        # Never return OTP in production.
        if settings.DEV_MODE:
            print(f"[SEVYA DEV OTP] {mobile_number}: {otp}")
        else:
            self.repository.rollback()
            # Integrate an SMS provider here.
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="OTP delivery provider is not configured",
            )

        self.repository.commit()

        return {
            "message": "OTP sent successfully"
        }

    def verify_otp(self, mobile_number: str, otp: str):
        allowed = otp_rate_limiter.check_and_record(
            key=f"verify_otp:{mobile_number}",
            max_requests=settings.OTP_VERIFY_RATE_LIMIT_MAX_ATTEMPTS,
            window_seconds=settings.OTP_VERIFY_RATE_LIMIT_WINDOW_SECONDS,
        )
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many OTP verification attempts. Please try again later.",
            )

        challenge = self.repository.get_latest_otp(mobile_number)

        if not challenge:
            raise HTTPException(
                status_code=400,
                detail="OTP not found or already used",
            )

        if _as_utc(challenge.expires_at) <= datetime.now(timezone.utc):
            self.repository.mark_otp_as_used(challenge)
            self.repository.commit()

            raise HTTPException(
                status_code=400,
                detail="OTP has expired",
            )

        if challenge.attempts >= settings.OTP_MAX_ATTEMPTS:
            self.repository.mark_otp_as_used(challenge)
            self.repository.commit()

            raise HTTPException(
                status_code=429,
                detail="Maximum OTP attempts exceeded",
            )

        if not verify_otp_hash(otp, challenge.otp_hash):
            self.repository.increment_otp_attempts(challenge)
            if challenge.attempts >= settings.OTP_MAX_ATTEMPTS:
                self.repository.mark_otp_as_used(challenge)
            self.repository.commit()

            raise HTTPException(
                status_code=400,
                detail="Invalid OTP",
            )

        self.repository.mark_otp_as_used(challenge)

        user = self.repository.get_user_by_mobile(mobile_number)

        is_new_user = user is None

        if is_new_user:
            user = self.repository.create_user(mobile_number)

        if not user.is_active:
            self.repository.rollback()

            raise HTTPException(
                status_code=403,
                detail="Your account is inactive",
            )

        if not user.is_verified:
            self.repository.update_user(user, is_verified=True)

        access_token = create_access_token(
            user_id=user.id,
            role=user.role,
        )

        refresh_token = create_refresh_token(user.id)

        self.repository.create_refresh_session(
            user_id=user.id,
            token_hash=hash_value(refresh_token),
            expires_at=datetime.now(timezone.utc) + timedelta(
                days=settings.REFRESH_TOKEN_EXPIRE_DAYS
            ),
        )

        self.repository.commit()
        self.repository.refresh(user)

        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "bearer",
            "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
            "role": user.role,
            "user_id": user.id,
            "is_new_user": is_new_user,
            "user": user,
        }

    def refresh_access_token(self, refresh_token: str):

        try:
            payload = decode_token(refresh_token)
        except JWTError:
            raise HTTPException(
                status_code=401,
                detail="Invalid refresh token",
            )

        if payload.get("type") != "refresh":
            raise HTTPException(
                status_code=401,
                detail="Invalid token type",
            )

        token_hash = hash_value(refresh_token)

        session = self.repository.get_refresh_session(token_hash)

        if not session:
            raise HTTPException(
                status_code=401,
                detail="Refresh session is invalid or revoked",
            )

        if session.revoked:
            # Refresh token reuse detection: revoke all sessions for this user.
            self.repository.revoke_all_user_sessions(session.user_id)
            self.repository.commit()

            raise HTTPException(
                status_code=401,
                detail="Refresh session is invalid or revoked",
            )

        if _as_utc(session.expires_at) <= datetime.now(timezone.utc):
            self.repository.revoke_refresh_session(session)
            self.repository.commit()

            raise HTTPException(
                status_code=401,
                detail="Refresh token expired",
            )

        user = self.repository.get_user_by_id(session.user_id)

        if not user or not user.is_active:
            self.repository.rollback()

            raise HTTPException(
                status_code=401,
                detail="User account is unavailable",
            )

        # Rotate refresh tokens: revoke the old one.
        self.repository.revoke_refresh_session(session)

        new_refresh_token = create_refresh_token(user.id)

        self.repository.create_refresh_session(
            user_id=user.id,
            token_hash=hash_value(new_refresh_token),
            expires_at=datetime.now(timezone.utc) + timedelta(
                days=settings.REFRESH_TOKEN_EXPIRE_DAYS
            ),
        )

        new_access_token = create_access_token(
            user_id=user.id,
            role=user.role,
        )

        self.repository.commit()

        return {
            "access_token": new_access_token,
            "refresh_token": new_refresh_token,
            "token_type": "bearer",
            "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        }

    def logout(self, refresh_token: str):

        token_hash = hash_value(refresh_token)

        session = self.repository.get_refresh_session(token_hash)

        if session and not session.revoked:
            self.repository.revoke_refresh_session(session)
            self.repository.commit()

        return {"message": "Logged out successfully"}
