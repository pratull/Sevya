from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.modules.auth.schemas import (
    MessageResponse,
    RefreshTokenRequest,
    RefreshTokenResponse,
    SendOTPRequest,
    TokenResponse,
    VerifyOTPRequest,
)
from app.modules.auth.service import AuthService


router = APIRouter()


@router.post("/send-otp", response_model=MessageResponse)
def send_otp(
    request: SendOTPRequest,
    db: Session = Depends(get_db),
):
    service = AuthService(db)

    return service.send_otp(request.mobile_number)


@router.post("/verify-otp", response_model=TokenResponse)
def verify_otp(
    request: VerifyOTPRequest,
    db: Session = Depends(get_db),
):
    service = AuthService(db)

    return service.verify_otp(
        request.mobile_number,
        request.otp,
    )


@router.post("/refresh", response_model=RefreshTokenResponse)
def refresh_token(
    request: RefreshTokenRequest,
    db: Session = Depends(get_db),
):
    service = AuthService(db)

    return service.refresh_access_token(
        request.refresh_token
    )


@router.post("/logout", response_model=MessageResponse)
def logout(
    request: RefreshTokenRequest,
    db: Session = Depends(get_db),
):
    service = AuthService(db)

    return service.logout(request.refresh_token)