
from datetime import datetime
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.modules.auth.models import (
    User,
    OTPChallenge,
    RefreshSession,
)


class AuthRepository:
    def __init__(self, db: Session):
        self.db = db

    # -------------------------
    # USER OPERATIONS
    # -------------------------

    def get_user_by_mobile(self, mobile_number: str) -> Optional[User]:
        statement = select(User).where(
            User.mobile_number == mobile_number
        )
        return self.db.scalar(statement)

    def get_user_by_id(self, user_id: str) -> Optional[User]:
        return self.db.get(User, user_id)

    def create_user(self, mobile_number: str) -> User:
        user = User(
            mobile_number=mobile_number,
            role="customer",
            is_active=True,
            is_verified=True,
        )

        self.db.add(user)
        self.db.flush()

        return user

    def update_user(
        self,
        user: User,
        **kwargs,
    ) -> User:
        for key, value in kwargs.items():
            if hasattr(user, key):
                setattr(user, key, value)

        self.db.flush()
        return user

    # -------------------------
    # OTP OPERATIONS
    # -------------------------

    def invalidate_previous_otps(
        self,
        mobile_number: str,
    ) -> None:
        statement = (
            update(OTPChallenge)
            .where(
                OTPChallenge.mobile_number == mobile_number,
                OTPChallenge.is_used.is_(False),
            )
            .values(is_used=True)
        )

        self.db.execute(statement)

    def create_otp(
        self,
        mobile_number: str,
        otp_hash: str,
        expires_at: datetime,
    ) -> OTPChallenge:
        otp = OTPChallenge(
            mobile_number=mobile_number,
            otp_hash=otp_hash,
            expires_at=expires_at,
            attempts=0,
            is_used=False,
        )

        self.db.add(otp)
        self.db.flush()

        return otp

    def get_latest_otp(
        self,
        mobile_number: str,
    ) -> Optional[OTPChallenge]:
        statement = (
            select(OTPChallenge)
            .where(
                OTPChallenge.mobile_number == mobile_number,
                OTPChallenge.is_used.is_(False),
            )
            .order_by(OTPChallenge.created_at.desc())
            .limit(1)
        )

        return self.db.scalar(statement)

    def increment_otp_attempts(
        self,
        otp: OTPChallenge,
    ) -> None:
        otp.attempts += 1
        self.db.flush()

    def mark_otp_as_used(
        self,
        otp: OTPChallenge,
    ) -> None:
        otp.is_used = True
        self.db.flush()

    # -------------------------
    # REFRESH TOKEN OPERATIONS
    # -------------------------

    def create_refresh_session(
        self,
        user_id: str,
        token_hash: str,
        expires_at: datetime,
    ) -> RefreshSession:
        session = RefreshSession(
            user_id=user_id,
            token_hash=token_hash,
            expires_at=expires_at,
            revoked=False,
        )

        self.db.add(session)
        self.db.flush()

        return session

    def get_refresh_session(
        self,
        token_hash: str,
    ) -> Optional[RefreshSession]:
        statement = select(RefreshSession).where(
            RefreshSession.token_hash == token_hash
        )

        return self.db.scalar(statement)

    def revoke_refresh_session(
        self,
        session: RefreshSession,
    ) -> None:
        session.revoked = True
        self.db.flush()

    def revoke_all_user_sessions(
        self,
        user_id: str,
    ) -> None:
        statement = (
            update(RefreshSession)
            .where(
                RefreshSession.user_id == user_id,
                RefreshSession.revoked.is_(False),
            )
            .values(revoked=True)
        )

        self.db.execute(statement)

    # -------------------------
    # TRANSACTION OPERATIONS
    # -------------------------

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()

    def refresh(self, instance) -> None:
        self.db.refresh(instance)
