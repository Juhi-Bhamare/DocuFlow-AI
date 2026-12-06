# DOCUFLOW AI - AUTHENTICATION API ROUTES

from fastapi import APIRouter, Response, status

from .auth_dependencies import (
    AuthServicesDependency,
    BearerToken,
    ClientIP
)

from .schemas.auth import (
    RegistrationStartRequest,
    RegistrationStartResponse,
    RegistrationOTPRequest,
    RegistrationOTPResponse,
    RegistrationOTPVerifyRequest,
    RegistrationOTPVerifyResponse,
    RegistrationCompleteRequest,
    AccountCreationResponse
)


# ==========================================
# 1. AUTHENTICATION ROUTER
# ==========================================

router = APIRouter(
    prefix="/auth",
    tags=["Authentication"]
)


# ==========================================
# 2. START REGISTRATION
# ==========================================

@router.post(
    "/register/start",
    response_model=RegistrationStartResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Start account registration"
)
def start_registration(
    payload: RegistrationStartRequest,
    response: Response,
    services: AuthServicesDependency,
    client_ip: ClientIP
) -> RegistrationStartResponse:

    response.headers["Cache-Control"] = "no-store"

    result = services.pending_registration.start_registration(
        full_name=payload.full_name,
        email=payload.email,
        phone_number=payload.phone_number,
        client_ip=client_ip
    )

    return RegistrationStartResponse(
        registration_token=result.registration_token,
        expires_at=result.expires_at
    )


# ==========================================
# 3. REQUEST REGISTRATION OTP
# ==========================================

@router.post(
    "/register/otp/request",
    response_model=RegistrationOTPResponse,
    status_code=status.HTTP_200_OK,
    summary="Request registration verification code"
)
def request_registration_otp(
    payload: RegistrationOTPRequest,
    response: Response,
    registration_token: BearerToken,
    services: AuthServicesDependency,
    client_ip: ClientIP
) -> RegistrationOTPResponse:

    response.headers["Cache-Control"] = "no-store"

    result = services.registration_otp.request_otp(
        registration_token=registration_token,
        channel=payload.channel,
        client_ip=client_ip
    )

    return RegistrationOTPResponse(
        challenge_id=result.challenge_id,
        channel=result.channel,
        expires_at=result.expires_at
    )


# ==========================================
# 4. VERIFY REGISTRATION OTP
# ==========================================

@router.post(
    "/register/otp/verify",
    response_model=RegistrationOTPVerifyResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify registration verification code"
)
def verify_registration_otp(
    payload: RegistrationOTPVerifyRequest,
    response: Response,
    registration_token: BearerToken,
    services: AuthServicesDependency,
    client_ip: ClientIP
) -> RegistrationOTPVerifyResponse:

    response.headers["Cache-Control"] = "no-store"

    result = services.registration_otp.verify_otp(
        registration_token=registration_token,
        challenge_id=payload.challenge_id,
        channel=payload.channel,
        code=payload.code.get_secret_value(),
        client_ip=client_ip
    )

    return RegistrationOTPVerifyResponse(
        verified=result.verified,
        remaining_attempts=result.remaining_attempts
    )


# ==========================================
# 5. COMPLETE ACCOUNT REGISTRATION
# ==========================================

@router.post(
    "/register/complete",
    response_model=AccountCreationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Complete verified account registration"
)
def complete_registration(
    payload: RegistrationCompleteRequest,
    response: Response,
    registration_token: BearerToken,
    services: AuthServicesDependency
) -> AccountCreationResponse:

    response.headers["Cache-Control"] = "no-store"

    result = services.account_creation.create_account(
        registration_token=registration_token,
        password=payload.password.get_secret_value()
    )

    return AccountCreationResponse(
        user_id=result.user_id,
        created_at=result.created_at,
        is_active=result.is_active
    )