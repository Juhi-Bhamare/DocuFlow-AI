# DOCUFLOW AI - AUTHENTICATION API ROUTES

from fastapi import APIRouter, Request, Response, status

from .auth_dependencies import (
    AuthServicesDependency,
    BearerToken,
    ClientIP,
    AuthenticatedUser,
    authentication_error
)

from .schemas.auth import (
    RegistrationStartRequest,
    RegistrationStartResponse,
    RegistrationOTPRequest,
    RegistrationOTPResponse,
    RegistrationOTPVerifyRequest,
    RegistrationOTPVerifyResponse,
    RegistrationCompleteRequest,
    AccountCreationResponse,
    LoginRequest,
    AuthSessionResponse
)

from .schemas.user_profile import (
    UserProfileResponse
)

from .services.access_token_service import (
    InvalidAccessToken
)

from .services.auth_browser_security import (
    validate_browser_request,
    set_refresh_cookie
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


# ==========================================
# 6. AUTHENTICATE USER AND CREATE SESSION
# ==========================================

@router.post(
    "/login",
    response_model=AuthSessionResponse,
    status_code=status.HTTP_200_OK,
    summary="Authenticate user and create session",
    description=(
        "Authenticate a verified account using its email "
        "address and password. Returns an opaque access "
        "token and issues a protected HttpOnly refresh "
        "token cookie. Requires a trusted browser origin."
    )
)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    services: AuthServicesDependency,
    client_ip: ClientIP
) -> AuthSessionResponse:

    response.headers["Cache-Control"] = "no-store"

    # Validate browser origin and transport before
    # performing expensive password verification
    # or creating an authentication session.

    validate_browser_request(
        request,
        require_origin=True
    )

    # Delegate credential validation, rate limiting,
    # account eligibility checks and transactional
    # session creation to the existing service.

    result = services.sessions.login(
        email=payload.email,
        password=payload.password.get_secret_value(),
        client_ip=client_ip,
        remember_me=payload.remember_me
    )

    # Construct and validate the public response.
    #
    # Refresh tokens and password hashes must never
    # appear in this JSON response.

    session_response = AuthSessionResponse(
        user_id=result.user_id,
        session_id=result.session_id,
        access_token=result.access_token,
        token_type="bearer",
        access_expires_at=result.access_expires_at,
        session_expires_at=result.session_expires_at,
        remember_me=result.remember_me
    )

    # Issue the refresh credential only through
    # a protected HttpOnly browser cookie.

    set_refresh_cookie(
        request,
        response,
        refresh_token=result.refresh_token,
        session_expires_at=result.session_expires_at,
        remember_me=result.remember_me
    )

    return session_response


# ==========================================
# 7. RETRIEVE AUTHENTICATED USER PROFILE
# ==========================================

@router.get(
    "/me",
    response_model=UserProfileResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve authenticated user profile",
    description=(
        "Retrieve the profile of the currently authenticated "
        "user. Requires a valid bearer access token. "
        "Account identity is determined exclusively from "
        "the authenticated session."
    )
)
def get_current_user(
    response: Response,
    principal: AuthenticatedUser,
    services: AuthServicesDependency
) -> UserProfileResponse:

    # Prevent authenticated profile information
    # from being stored by browsers or intermediaries.

    response.headers["Cache-Control"] = "no-store"

    # The authentication dependency has already
    # validated the access token and established
    # the authenticated user and session identity.
    #
    # Recheck account and session eligibility
    # while retrieving permitted profile fields.

    try:

        result = services.user_profiles.get_profile(
            principal
        )

    except InvalidAccessToken:

        raise authentication_error() from None

    # Explicitly construct the public response.
    #
    # Never serialize the entire database user object.
    # Password hashes, tokens and internal security
    # credentials must never appear in this response.

    return UserProfileResponse(
        user_id=result.user_id,
        full_name=result.full_name,
        email=result.email,
        phone_number=result.phone_number,
        email_verified=result.email_verified,
        phone_verified=result.phone_verified,
        is_active=result.is_active,
        created_at=result.created_at,
        updated_at=result.updated_at
    )