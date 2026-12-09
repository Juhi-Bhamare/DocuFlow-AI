# DOCUFLOW AI - AUTHENTICATION API ROUTES

from fastapi import (
    APIRouter,
    HTTPException,
    Request,
    Response,
    status
)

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
    AuthSessionResponse,
    AuthMessageResponse,
    PasswordRecoveryRequest,
    PasswordRecoveryVerifyRequest,
    PasswordRecoveryVerifyResponse,
    PasswordResetRequest,
    PasswordChangeRequest
)

from .schemas.user_profile import (
    UserProfileResponse,
    UserProfileUpdateRequest
)

from .services.access_token_service import (
    InvalidAccessToken
)

from .services.auth_browser_security import (
    validate_browser_request,
    set_refresh_cookie,
    read_refresh_cookie,
    clear_refresh_cookie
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

    validate_browser_request(
        request,
        require_origin=True
    )

    result = services.sessions.login(
        email=payload.email,
        password=payload.password.get_secret_value(),
        client_ip=client_ip,
        remember_me=payload.remember_me
    )

    session_response = AuthSessionResponse(
        user_id=result.user_id,
        session_id=result.session_id,
        access_token=result.access_token,
        token_type="bearer",
        access_expires_at=result.access_expires_at,
        session_expires_at=result.session_expires_at,
        remember_me=result.remember_me
    )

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

    response.headers["Cache-Control"] = "no-store"

    try:

        result = services.user_profiles.get_profile(
            principal
        )

    except InvalidAccessToken:

        raise authentication_error() from None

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


# ==========================================
# 8. REFRESH AUTHENTICATION SESSION
# ==========================================

@router.post(
    "/refresh",
    response_model=AuthSessionResponse,
    status_code=status.HTTP_200_OK,
    summary="Refresh authentication session",
    description=(
        "Renew an existing authentication session using "
        "its protected HttpOnly refresh cookie. Rotates "
        "both access and refresh credentials without "
        "extending the original session lifetime. "
        "Requires a trusted browser origin. "
        "A valid access token is not required."
    )
)
def refresh_session(
    request: Request,
    response: Response,
    services: AuthServicesDependency
) -> AuthSessionResponse:

    response.headers["Cache-Control"] = "no-store"

    # Validate transport and browser origin before
    # reading or processing refresh credentials.

    validate_browser_request(
        request,
        require_origin=True
    )

    # Accept the refresh credential exclusively
    # through the protected browser cookie.

    refresh_token = read_refresh_cookie(
        request
    )

    # Rotate credentials using the existing
    # transactional authentication service.
    #
    # Known authentication exceptions propagate
    # to the centralized API error handler.

    result = services.refresh_tokens.rotate(
        refresh_token
    )

    # Never include refresh credentials in JSON.

    session_response = AuthSessionResponse(
        user_id=result.user_id,
        session_id=result.session_id,
        access_token=result.access_token,
        token_type="bearer",
        access_expires_at=result.access_expires_at,
        session_expires_at=result.session_expires_at,
        remember_me=result.remember_me
    )

    # Preserve Remember Me and the original
    # absolute session expiration.

    set_refresh_cookie(
        request,
        response,
        refresh_token=result.refresh_token,
        session_expires_at=result.session_expires_at,
        remember_me=result.remember_me
    )

    return session_response


# ==========================================
# 9. LOGOUT FROM CURRENT SESSION
# ==========================================

@router.post(
    "/logout",
    response_model=AuthMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Log out from current session",
    description=(
        "Revoke the session associated with the protected "
        "refresh cookie and remove that cookie from the "
        "browser. Requires a trusted browser origin. "
        "A valid access token is not required. Repeated "
        "logout requests are safe."
    )
)
def logout_current_session(
    request: Request,
    response: Response,
    services: AuthServicesDependency
) -> AuthMessageResponse:

    response.headers["Cache-Control"] = "no-store"

    # Prevent cross-origin requests from
    # triggering unwanted logout operations.

    validate_browser_request(
        request,
        require_origin=True
    )

    refresh_token = None

    try:

        refresh_token = read_refresh_cookie(
            request
        )

    except HTTPException as exception:

        # Missing, malformed or ambiguous
        # refresh cookies do not prevent
        # local browser credential removal.
        #
        # Preserve all other security and
        # service availability failures.

        if exception.status_code != 401:

            raise

    # Revoke the associated session when a
    # structurally valid credential is available.
    #
    # An expired, unknown or previously revoked
    # session does not require additional changes.
    #
    # Database failures must propagate rather
    # than incorrectly reporting successful
    # server-side revocation.

    if refresh_token is not None:

        services.session_revocation.logout_current(
            refresh_token
        )

    # Remove the browser cookie only after the
    # revocation operation has returned.

    clear_refresh_cookie(
        request,
        response
    )

    # Return a generic response regardless of
    # whether an active session was discovered.

    return AuthMessageResponse(
        message="Logged out successfully."
    )


# ==========================================
# 10. LOGOUT FROM ALL USER SESSIONS
# ==========================================

@router.post(
    "/logout-all",
    response_model=AuthMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Log out from all devices",
    description=(
        "Revoke all active authentication sessions "
        "belonging to the authenticated account and "
        "remove the current browser's refresh cookie. "
        "Requires a valid bearer access token and a "
        "trusted browser origin."
    )
)
def logout_all_sessions(
    request: Request,
    response: Response,
    access_token: BearerToken,
    services: AuthServicesDependency
) -> AuthMessageResponse:

    response.headers["Cache-Control"] = "no-store"

    validate_browser_request(
        request,
        require_origin=True
    )

    # The service validates the access token,
    # account eligibility, session expiration
    # and session ownership inside its database
    # transaction.
    #
    # Never accept user IDs or session IDs from
    # the request body to determine ownership.

    services.session_revocation.logout_all(
        access_token
    )

    # Clear the current browser's refresh cookie
    # only after successful database revocation.

    clear_refresh_cookie(
        request,
        response
    )

    # Do not expose internal session identifiers
    # or the number of sessions revoked.

    return AuthMessageResponse(
        message="Logged out from all devices successfully."
    )


# ==========================================
# 11. REQUEST PASSWORD RECOVERY
# ==========================================

@router.post(
    "/password/recovery/request",
    response_model=AuthMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Request password recovery code",
    description=(
        "Request an email verification code for password "
        "recovery. Returns a generic response regardless "
        "of whether an eligible account exists. "
        "Requires a trusted browser origin. "
        "Authentication is not required."
    )
)
def request_password_recovery(
    payload: PasswordRecoveryRequest,
    request: Request,
    response: Response,
    services: AuthServicesDependency,
    client_ip: ClientIP
) -> AuthMessageResponse:

    response.headers["Cache-Control"] = "no-store"

    # Validate the browser request before
    # performing account recovery operations.

    validate_browser_request(
        request,
        require_origin=True
    )

    # The existing service handles normalization,
    # account eligibility, rate limiting,
    # OTP issuance and email delivery.
    #
    # Its generic message must not disclose
    # whether the requested account exists.

    message = services.recovery_request.request_recovery(
        email=payload.email,
        client_ip=client_ip
    )

    return AuthMessageResponse(
        message=message
    )


# ==========================================
# 12. VERIFY PASSWORD RECOVERY OTP
# ==========================================

@router.post(
    "/password/recovery/verify",
    response_model=PasswordRecoveryVerifyResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify password recovery code",
    description=(
        "Verify an email recovery code and issue a "
        "short-lived, single-use password reset token. "
        "Successful verification consumes the recovery "
        "code and invalidates previous unused reset "
        "credentials. Requires a trusted browser origin."
    )
)
def verify_password_recovery(
    payload: PasswordRecoveryVerifyRequest,
    request: Request,
    response: Response,
    services: AuthServicesDependency,
    client_ip: ClientIP
) -> PasswordRecoveryVerifyResponse:

    response.headers["Cache-Control"] = "no-store"

    validate_browser_request(
        request,
        require_origin=True
    )

    # Verification failures propagate through
    # the centralized authentication error handler.
    #
    # Never expose recovery challenge IDs,
    # internal account identifiers or OTP hashes.

    result = services.recovery_verification.verify_recovery(
        email=payload.email,
        code=payload.code.get_secret_value(),
        client_ip=client_ip
    )

    # The reset token is intentionally returned
    # only after successful OTP verification.

    return PasswordRecoveryVerifyResponse(
        reset_token=result.reset_token,
        expires_at=result.expires_at
    )


# ==========================================
# 13. RESET FORGOTTEN PASSWORD
# ==========================================

@router.post(
    "/password/reset",
    response_model=AuthMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Reset forgotten password",
    description=(
        "Reset an account password using a valid "
        "single-use password reset credential. "
        "Consumes the reset token, invalidates outstanding "
        "recovery credentials and revokes existing account "
        "sessions. Requires a trusted browser origin. "
        "An existing authenticated session is not required."
    )
)
def reset_forgotten_password(
    payload: PasswordResetRequest,
    request: Request,
    response: Response,
    services: AuthServicesDependency,
    client_ip: ClientIP
) -> AuthMessageResponse:

    response.headers["Cache-Control"] = "no-store"

    validate_browser_request(
        request,
        require_origin=True
    )

    # The reset token determines account ownership.
    #
    # The service validates the credential,
    # securely hashes the new password,
    # consumes the reset token and revokes
    # existing sessions in a database transaction.

    services.password_reset.reset_password(
        reset_token=payload.reset_token.get_secret_value(),
        new_password=payload.new_password.get_secret_value(),
        client_ip=client_ip
    )

    # Remove the current browser's refresh cookie
    # only after the password reset has committed.

    clear_refresh_cookie(
        request,
        response
    )

    # Do not expose password hashes, internal
    # account identifiers or revoked session counts.

    return AuthMessageResponse(
        message=(
            "Password reset successfully. "
            "Please log in with your new password."
        )
    )


# ==========================================
# 14. CHANGE AUTHENTICATED USER PASSWORD
# ==========================================

@router.post(
    "/password/change",
    response_model=AuthMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Change authenticated user password",
    description=(
        "Change the authenticated account password "
        "after verifying the existing password. "
        "Revokes all existing account sessions, including "
        "the current session, and invalidates outstanding "
        "password recovery credentials. Requires a valid "
        "bearer access token and a trusted browser origin."
    )
)
def change_current_password(
    payload: PasswordChangeRequest,
    request: Request,
    response: Response,
    access_token: BearerToken,
    services: AuthServicesDependency,
    client_ip: ClientIP
) -> AuthMessageResponse:

    response.headers["Cache-Control"] = "no-store"

    validate_browser_request(
        request,
        require_origin=True
    )

    # The account identity is determined exclusively
    # from the authenticated access token.
    #
    # The service verifies the current password,
    # applies existing login rate limits, validates
    # the replacement password and revalidates the
    # authentication session under database locks.

    services.password_change.change_password(
        access_token=access_token,
        current_password=(
            payload.current_password.get_secret_value()
        ),
        new_password=(
            payload.new_password.get_secret_value()
        ),
        client_ip=client_ip
    )

    # The service has committed the password change
    # and revoked existing sessions.
    #
    # Clear the browser credential only after
    # successful completion of that transaction.

    clear_refresh_cookie(
        request,
        response
    )

    return AuthMessageResponse(
        message=(
            "Password changed successfully. "
            "Please log in with your new password."
        )
    )


# ==========================================
# 15. UPDATE AUTHENTICATED USER PROFILE
# ==========================================

@router.patch(
    "/me",
    response_model=UserProfileResponse,
    status_code=status.HTTP_200_OK,
    summary="Update authenticated user profile",
    description=(
        "Update the authenticated user's full name. "
        "Requires a valid bearer access token and a "
        "trusted browser origin. Account identity is "
        "determined exclusively from the access token. "
        "Existing authentication sessions are preserved."
    )
)
def update_current_user(
    payload: UserProfileUpdateRequest,
    request: Request,
    response: Response,
    access_token: BearerToken,
    services: AuthServicesDependency
) -> UserProfileResponse:

    response.headers["Cache-Control"] = "no-store"

    validate_browser_request(
        request,
        require_origin=True
    )

    # The service authenticates the original access token
    # and revalidates it under user and session row locks.
    # Name validation errors use the centralized handler.

    try:

        result = services.user_profiles.update_profile(
            access_token=access_token,
            full_name=payload.full_name
        )

    except InvalidAccessToken:

        raise authentication_error() from None

    # Return only permitted profile fields.
    # Do not rotate credentials or modify refresh cookies.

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


# Authenticated contact changes
from .schemas.contact_change import ContactChangeRequest, ContactChangeVerify, ContactChangeResponse
from .services.contact_change_service import (
    ContactValidationError, ContactUnavailableError, ContactConflictError,
    ContactDeliveryError, ContactRateLimitError
)

def _contact_error(exc):
    if isinstance(exc, ContactValidationError):
        return HTTPException(422, "Invalid replacement contact.")
    if isinstance(exc, ContactConflictError):
        return HTTPException(409, "Replacement contact unavailable.")
    if isinstance(exc, ContactRateLimitError):
        return HTTPException(429, "Too many requests.", headers={"Retry-After": str(exc.retry_after_seconds)})
    if isinstance(exc, ContactDeliveryError):
        return HTTPException(503, "Verification delivery unavailable.")
    return HTTPException(400, "Contact verification unavailable.")

_CONTACT_ERRORS = (ContactValidationError, ContactUnavailableError, ContactConflictError, ContactDeliveryError, ContactRateLimitError)

@router.post("/contact/request", response_model=ContactChangeResponse)
def request_contact_change(payload: ContactChangeRequest, request: Request, response: Response,
                           access_token: BearerToken, services: AuthServicesDependency, client_ip: ClientIP):
    response.headers["Cache-Control"] = "no-store"
    validate_browser_request(request, require_origin=True)
    try:
        issued = services.contact_changes.request(kind=payload.kind, destination=payload.destination,
            current_password=payload.current_password.get_secret_value(), access_token=access_token, client_ip=client_ip)
    except _CONTACT_ERRORS as exc:
        raise _contact_error(exc) from None
    return ContactChangeResponse(challenge_id=issued.challenge_id, expires_at=issued.expires_at, channel=issued.channel)

@router.post("/contact/verify", response_model=AuthMessageResponse)
def verify_contact_change(payload: ContactChangeVerify, request: Request, response: Response,
                          access_token: BearerToken, services: AuthServicesDependency, client_ip: ClientIP):
    response.headers["Cache-Control"] = "no-store"
    validate_browser_request(request, require_origin=True)
    try:
        services.contact_changes.verify(kind=payload.kind, destination=payload.destination,
            current_password=payload.current_password.get_secret_value(), access_token=access_token,
            client_ip=client_ip, challenge_id=payload.challenge_id, code=payload.code.get_secret_value())
    except _CONTACT_ERRORS as exc:
        raise _contact_error(exc) from None
    clear_refresh_cookie(request, response)
    return AuthMessageResponse(message="Contact updated successfully. Please log in again.")

# Active session management
from uuid import UUID
from typing import Annotated
from fastapi import Query
from .schemas.session_management import ActiveSessionList


@router.get("/sessions", response_model=ActiveSessionList)
def list_active_sessions(response: Response, access_token: BearerToken,
                         services: AuthServicesDependency,
                         limit: Annotated[int, Query(ge=1, le=100)] = 50,
                         offset: Annotated[int, Query(ge=0, le=2147483647)] = 0):
    response.headers["Cache-Control"] = "no-store"
    return ActiveSessionList(**services.session_revocation.list_active(
        access_token, limit=limit, offset=offset))


@router.post("/sessions/revoke-others", response_model=AuthMessageResponse)
def revoke_other_sessions(request: Request, response: Response,
                          access_token: BearerToken, services: AuthServicesDependency):
    response.headers["Cache-Control"] = "no-store"
    validate_browser_request(request, require_origin=True)
    services.session_revocation.revoke_others(access_token)
    return AuthMessageResponse(message="Other sessions signed out successfully.")


@router.delete("/sessions/{session_id}", response_model=AuthMessageResponse)
def revoke_selected_session(session_id: UUID, request: Request, response: Response,
                            access_token: BearerToken, services: AuthServicesDependency):
    response.headers["Cache-Control"] = "no-store"
    validate_browser_request(request, require_origin=True)
    is_current = services.session_revocation.revoke_selected(access_token, session_id)
    if is_current is None:
        raise HTTPException(status_code=404, detail="Session not found.")
    if is_current:
        clear_refresh_cookie(request, response)
    return AuthMessageResponse(message="Session signed out successfully.")


# Account preferences and password-confirmed deletion
from .schemas.account_settings import PreferencesUpdate, PreferencesResponse, AccountDeletionRequest
from .services.account_settings_service import AccountSettingsService, AccountDeletionBlocked


def _account_settings(services):
    return AccountSettingsService(services.database, services.login_credentials,
                                  services.access_tokens, services.session_revocation)


@router.get("/preferences", response_model=PreferencesResponse)
def get_preferences(response: Response, access_token: BearerToken, services: AuthServicesDependency):
    response.headers["Cache-Control"] = "no-store"
    return PreferencesResponse(**_account_settings(services).get_preferences(access_token))


@router.put("/preferences", response_model=PreferencesResponse)
def update_preferences(payload: PreferencesUpdate, request: Request, response: Response,
                       access_token: BearerToken, services: AuthServicesDependency):
    response.headers["Cache-Control"] = "no-store"
    validate_browser_request(request, require_origin=True)
    return PreferencesResponse(**_account_settings(services).update_preferences(
        access_token, theme=payload.theme, answer_language=payload.answer_language))


@router.delete("/me", response_model=AuthMessageResponse)
def delete_account(payload: AccountDeletionRequest, request: Request, response: Response,
                   access_token: BearerToken, services: AuthServicesDependency, client_ip: ClientIP):
    response.headers["Cache-Control"] = "no-store"
    validate_browser_request(request, require_origin=True)
    try:
        _account_settings(services).delete_account(access_token=access_token,
            current_password=payload.current_password.get_secret_value(), client_ip=client_ip)
    except AccountDeletionBlocked:
        raise HTTPException(status_code=409, detail="Remove owned documents and resolve review records before deleting your account.") from None
    clear_refresh_cookie(request, response)
    return AuthMessageResponse(message="Account deleted successfully.")
