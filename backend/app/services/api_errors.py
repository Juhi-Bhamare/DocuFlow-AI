# DOCUFLOW AI - CENTRALIZED API ERROR HANDLING

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from pydantic import BaseModel, ConfigDict

from sqlalchemy.exc import (
    OperationalError,
    TimeoutError as DatabaseTimeoutError
)

from starlette.exceptions import (
    HTTPException as StarletteHTTPException
)

from .pending_registration_service import (
    RegistrationValidationError,
    RegistrationRateLimitError
)

from .registration_otp_service import (
    RegistrationOTPUnavailable,
    RegistrationOTPRateLimitError,
    RegistrationOTPDeliveryError
)

from .otp_challenge_service import (
    OTPResendCooldownError
)

from .account_creation_service import (
    AccountCreationUnavailable,
    AccountCreationPasswordError,
    AccountCreationConflict,
    AccountCreationBusyError
)

from .login_credential_service import (
    InvalidLoginCredentials,
    LoginRateLimitError,
    LoginBusyError
)

from .access_token_service import (
    InvalidAccessToken
)

from .refresh_token_service import (
    InvalidRefreshToken,
    RefreshTokenReplayDetected
)

from .password_recovery_request_service import (
    PasswordRecoveryRateLimitError
)

from .password_recovery_verification_service import (
    InvalidRecoveryCode,
    RecoveryVerificationRateLimitError
)

from .password_reset_service import (
    InvalidPasswordResetToken,
    PasswordResetValidationError,
    PasswordResetBusyError,
    PasswordResetRateLimitError
)

from .password_change_service import (
    PasswordChangeValidationError,
    PasswordChangeBusyError
)


# ==========================================
# 1. STANDARD ERROR RESPONSE SCHEMAS
# ==========================================

class ErrorInformation(BaseModel):

    model_config = ConfigDict(extra="forbid")

    code: str
    message: str


class APIErrorResponse(BaseModel):

    model_config = ConfigDict(extra="forbid")

    error: ErrorInformation


# ==========================================
# 2. SAFE HTTP ERROR MESSAGES
# ==========================================

HTTP_ERRORS = {
    400: (
        "BAD_REQUEST",
        "The request could not be processed."
    ),
    401: (
        "UNAUTHORIZED",
        "Authentication is required."
    ),
    403: (
        "FORBIDDEN",
        "Access to this resource is forbidden."
    ),
    404: (
        "NOT_FOUND",
        "The requested resource was not found."
    ),
    405: (
        "METHOD_NOT_ALLOWED",
        "This HTTP method is not allowed."
    ),
    409: (
        "CONFLICT",
        "The request conflicts with the current resource state."
    ),
    413: (
        "FILE_TOO_LARGE",
        "The uploaded content exceeds the permitted size."
    ),
    415: (
        "UNSUPPORTED_MEDIA_TYPE",
        "The supplied media type is not supported."
    ),
    422: (
        "VALIDATION_ERROR",
        "The request contains invalid or missing information."
    ),
    429: (
        "TOO_MANY_REQUESTS",
        "Too many requests. Please try again later."
    ),
    500: (
        "INTERNAL_SERVER_ERROR",
        "An unexpected server error occurred."
    ),
    503: (
        "SERVICE_UNAVAILABLE",
        "A required service is currently unavailable."
    )
}


# ==========================================
# 3. AUTHENTICATION ERROR CLASSIFICATION
# ==========================================

AUTHENTICATION_ERRORS = (
    RegistrationOTPUnavailable,
    AccountCreationUnavailable,
    InvalidLoginCredentials,
    InvalidAccessToken,
    InvalidRefreshToken,
    RefreshTokenReplayDetected,
    InvalidRecoveryCode,
    InvalidPasswordResetToken
)

VALIDATION_ERRORS = (
    RegistrationValidationError,
    AccountCreationPasswordError,
    PasswordResetValidationError,
    PasswordChangeValidationError
)

RATE_LIMIT_ERRORS = (
    RegistrationRateLimitError,
    RegistrationOTPRateLimitError,
    OTPResendCooldownError,
    LoginRateLimitError,
    PasswordRecoveryRateLimitError,
    RecoveryVerificationRateLimitError,
    PasswordResetRateLimitError
)

BUSY_ERRORS = (
    AccountCreationBusyError,
    LoginBusyError,
    PasswordResetBusyError,
    PasswordChangeBusyError
)

AUTH_ERROR_STATUS = {
    **{
        error: 401
        for error in AUTHENTICATION_ERRORS
    },
    **{
        error: 422
        for error in VALIDATION_ERRORS
    },
    **{
        error: 429
        for error in RATE_LIMIT_ERRORS
    },
    **{
        error: 503
        for error in BUSY_ERRORS
    },

    AccountCreationConflict: 409,

    RegistrationOTPDeliveryError: 503
}


# ==========================================
# 4. BUILD STANDARDIZED ERROR RESPONSE
# ==========================================

def build_error_response(
    status_code: int,
    error_code: str,
    message: str,
    headers: dict[str, str] | None = None
) -> JSONResponse:

    payload = APIErrorResponse(
        error=ErrorInformation(
            code=error_code,
            message=message
        )
    )

    response = JSONResponse(
        status_code=status_code,
        content=payload.model_dump(mode="json"),
        headers=headers
    )

    # Error responses must not be cached.

    response.headers["Cache-Control"] = "no-store"

    return response


# ==========================================
# 5. SAFE STATUS-BASED RESPONSE
# ==========================================

def build_status_error(
    status_code: int,
    headers: dict[str, str] | None = None
) -> JSONResponse:

    if not 400 <= status_code <= 599:

        status_code = 500

    error_code, message = HTTP_ERRORS.get(
        status_code,
        (
            "HTTP_ERROR",
            "The request could not be completed."
        )
    )

    return build_error_response(
        status_code=status_code,
        error_code=error_code,
        message=message,
        headers=headers
    )


# ==========================================
# 6. HTTP EXCEPTION HANDLER
# ==========================================

async def http_exception_handler(
    request: Request,
    exception: StarletteHTTPException
) -> JSONResponse:

    # Preserve only protocol-related headers
    # supplied by trusted application code.

    allowed_headers = {
        "allow",
        "www-authenticate",
        "retry-after"
    }

    headers = {
        key: value
        for key, value in (exception.headers or {}).items()
        if key.lower() in allowed_headers
    }

    # Never expose raw exception details.

    return build_status_error(
        status_code=exception.status_code,
        headers=headers
    )


# ==========================================
# 7. REQUEST VALIDATION ERROR HANDLER
# ==========================================

async def validation_exception_handler(
    request: Request,
    exception: RequestValidationError
) -> JSONResponse:

    # Validation errors can contain passwords,
    # OTPs, tokens and other submitted values.
    #
    # Never return exception.errors(),
    # exception.body or str(exception).

    return build_status_error(422)


# ==========================================
# 8. DATABASE EXCEPTION HANDLER
# ==========================================

async def database_exception_handler(
    request: Request,
    exception: Exception
) -> JSONResponse:

    return build_error_response(
        status_code=503,
        error_code="DATABASE_UNAVAILABLE",
        message="The database is temporarily unavailable."
    )


# ==========================================
# 9. AUTHENTICATION EXCEPTION HANDLER
# ==========================================

def get_authentication_error_status(
    exception: Exception
) -> int:

    # Match known exception classes and their
    # subclasses without inspecting error text.

    for exception_type in type(exception).__mro__:

        if exception_type in AUTH_ERROR_STATUS:

            return AUTH_ERROR_STATUS[
                exception_type
            ]

    return 500


def get_safe_retry_after(
    exception: Exception
) -> str:

    retry_after = getattr(
        exception,
        "retry_after_seconds",
        None
    )

    # Accept only bounded integer values.
    # Never forward arbitrary exception content
    # through an HTTP response header.

    if (
        type(retry_after) is not int
        or not 1 <= retry_after <= 86400
    ):

        retry_after = 60

    return str(retry_after)


async def authentication_exception_handler(
    request: Request,
    exception: Exception
) -> JSONResponse:

    status_code = get_authentication_error_status(
        exception
    )

    headers = {}

    if status_code == 401:

        headers["WWW-Authenticate"] = "Bearer"

    elif status_code == 429:

        headers["Retry-After"] = (
            get_safe_retry_after(exception)
        )

    elif isinstance(exception, BUSY_ERRORS):

        # Short retry interval for temporary
        # password hashing capacity exhaustion.

        headers["Retry-After"] = "1"

    # Return only predefined error messages.
    #
    # In particular, refresh-token replay errors
    # must look like ordinary invalid credentials.

    return build_status_error(
        status_code=status_code,
        headers=headers
    )


# ==========================================
# 10. UNEXPECTED EXCEPTION HANDLER
# ==========================================

async def unexpected_exception_handler(
    request: Request,
    exception: Exception
) -> JSONResponse:

    # Never return stack traces, database URLs,
    # internal file paths or exception messages.

    return build_status_error(500)


# ==========================================
# 11. REGISTER APPLICATION ERROR HANDLERS
# ==========================================

def register_exception_handlers(
    application: FastAPI
) -> None:

    application.add_exception_handler(
        StarletteHTTPException,
        http_exception_handler
    )

    application.add_exception_handler(
        RequestValidationError,
        validation_exception_handler
    )

    application.add_exception_handler(
        OperationalError,
        database_exception_handler
    )

    application.add_exception_handler(
        DatabaseTimeoutError,
        database_exception_handler
    )

    # Register explicitly recognized
    # authentication service exceptions.

    for exception_type in AUTH_ERROR_STATUS:

        application.add_exception_handler(
            exception_type,
            authentication_exception_handler
        )

    application.add_exception_handler(
        Exception,
        unexpected_exception_handler
    )


# ==========================================
# 12. AUTOMATED API ERROR HANDLING TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from fastapi import HTTPException
    from fastapi.testclient import TestClient

    from ..schemas.auth import LoginRequest


    class APIErrorHandlingTests(unittest.TestCase):

        def setUp(self):

            app = FastAPI(debug=False)

            register_exception_handlers(app)

            self.raised_exception = RuntimeError(
                "PRIVATE_SYNTHETIC_ERROR"
            )

            @app.get("/success")
            def success():

                return {"status": "ok"}

            @app.get("/number/{value}")
            def number(value: int):

                return {"value": value}

            @app.get("/conflict")
            def conflict():

                raise HTTPException(
                    status_code=409,
                    detail="PRIVATE_DOCUMENT_CONTENT"
                )

            @app.get("/unauthorized")
            def unauthorized():

                raise HTTPException(
                    status_code=401,
                    detail="PRIVATE_AUTH_INFORMATION",
                    headers={
                        "WWW-Authenticate": "Bearer"
                    }
                )

            @app.get("/database-failure")
            def database_failure():

                raise OperationalError(
                    None,
                    None,
                    Exception("PRIVATE_DATABASE_PASSWORD")
                )

            @app.get("/database-timeout")
            def database_timeout():

                raise DatabaseTimeoutError(
                    "PRIVATE_DATABASE_TIMEOUT"
                )

            @app.get("/unexpected-failure")
            def unexpected_failure():

                raise RuntimeError(
                    "PRIVATE_INTERNAL_FILE_PATH"
                )

            @app.get("/auth-error")
            def auth_error():

                raise self.raised_exception

            @app.post("/login-validation")
            def login_validation(request: LoginRequest):

                return {"status": "ok"}

            @app.get("/header-test")
            def header_test():

                raise HTTPException(
                    status_code=429,
                    detail="PRIVATE_RATE_LIMIT_DETAILS",
                    headers={
                        "Retry-After": "45",
                        "X-Private-Information": "PRIVATE_SECRET"
                    }
                )

            self.client = TestClient(
                app,
                raise_server_exceptions=False
            )

            self.client.__enter__()

            self.addCleanup(
                self.client.__exit__,
                None,
                None,
                None
            )

        # ==================================
        # RESPONSE VERIFICATION HELPER
        # ==================================

        def verify_error(
            self,
            response,
            expected_status,
            expected_code
        ):

            self.assertEqual(
                response.status_code,
                expected_status
            )

            data = APIErrorResponse.model_validate(
                response.json()
            )

            self.assertEqual(
                data.error.code,
                expected_code
            )

            self.assertTrue(data.error.message)

            self.assertNotIn(
                "PRIVATE_",
                response.text
            )

            self.assertEqual(
                response.headers["cache-control"],
                "no-store"
            )

        # ==================================
        # EXISTING API REGRESSION TESTS
        # ==================================

        def test_successful_response_unchanged(self):

            response = self.client.get("/success")

            self.assertEqual(response.status_code, 200)

            self.assertEqual(
                response.json(),
                {"status": "ok"}
            )

        def test_resource_not_found(self):

            response = self.client.get("/nonexistent")

            self.verify_error(
                response, 404, "NOT_FOUND"
            )

        def test_invalid_http_method(self):

            response = self.client.post("/success")

            self.verify_error(
                response, 405, "METHOD_NOT_ALLOWED"
            )

            self.assertIn(
                "GET",
                response.headers["allow"]
            )

        def test_request_validation_failure(self):

            response = self.client.get(
                "/number/PRIVATE_INVALID_INPUT"
            )

            self.verify_error(
                response, 422, "VALIDATION_ERROR"
            )

        def test_conflict_error(self):

            response = self.client.get("/conflict")

            self.verify_error(
                response, 409, "CONFLICT"
            )

        def test_authentication_header_preserved(self):

            response = self.client.get(
                "/unauthorized"
            )

            self.verify_error(
                response, 401, "UNAUTHORIZED"
            )

            self.assertEqual(
                response.headers["www-authenticate"],
                "Bearer"
            )

        def test_database_failure(self):

            response = self.client.get(
                "/database-failure"
            )

            self.verify_error(
                response, 503, "DATABASE_UNAVAILABLE"
            )

        def test_database_timeout(self):

            response = self.client.get(
                "/database-timeout"
            )

            self.verify_error(
                response, 503, "DATABASE_UNAVAILABLE"
            )

        def test_unexpected_server_failure(self):

            response = self.client.get(
                "/unexpected-failure"
            )

            self.verify_error(
                response, 500, "INTERNAL_SERVER_ERROR"
            )

        # ==================================
        # AUTHENTICATION ERROR TESTS
        # ==================================

        def test_invalid_authentication_errors(self):

            for exception_type in AUTHENTICATION_ERRORS:

                with self.subTest(
                    exception=exception_type.__name__
                ):

                    self.raised_exception = exception_type(
                        "PRIVATE_AUTH_CREDENTIAL"
                    )

                    response = self.client.get(
                        "/auth-error"
                    )

                    self.verify_error(
                        response, 401, "UNAUTHORIZED"
                    )

                    self.assertEqual(
                        response.headers["www-authenticate"],
                        "Bearer"
                    )

        def test_authentication_validation_errors(self):

            for exception_type in VALIDATION_ERRORS:

                with self.subTest(
                    exception=exception_type.__name__
                ):

                    self.raised_exception = exception_type(
                        "PRIVATE_PASSWORD_INFORMATION"
                    )

                    response = self.client.get(
                        "/auth-error"
                    )

                    self.verify_error(
                        response, 422, "VALIDATION_ERROR"
                    )

        def test_authentication_rate_limit_errors(self):

            for exception_type in RATE_LIMIT_ERRORS:

                with self.subTest(
                    exception=exception_type.__name__
                ):

                    self.raised_exception = (
                        exception_type(45)
                    )

                    response = self.client.get(
                        "/auth-error"
                    )

                    self.verify_error(
                        response, 429, "TOO_MANY_REQUESTS"
                    )

                    self.assertEqual(
                        response.headers["retry-after"],
                        "45"
                    )

        def test_password_hashing_busy_errors(self):

            for exception_type in BUSY_ERRORS:

                with self.subTest(
                    exception=exception_type.__name__
                ):

                    self.raised_exception = exception_type(
                        "PRIVATE_HASHING_INFORMATION"
                    )

                    response = self.client.get(
                        "/auth-error"
                    )

                    self.verify_error(
                        response, 503, "SERVICE_UNAVAILABLE"
                    )

                    self.assertEqual(
                        response.headers["retry-after"],
                        "1"
                    )

        def test_account_creation_conflict(self):

            self.raised_exception = AccountCreationConflict(
                "PRIVATE_EXISTING_EMAIL"
            )

            response = self.client.get("/auth-error")

            self.verify_error(
                response, 409, "CONFLICT"
            )

        def test_otp_delivery_failure(self):

            self.raised_exception = (
                RegistrationOTPDeliveryError(
                    "PRIVATE_SMTP_CREDENTIALS"
                )
            )

            response = self.client.get("/auth-error")

            self.verify_error(
                response, 503, "SERVICE_UNAVAILABLE"
            )

        # ==================================
        # REFRESH TOKEN REPLAY PROTECTION
        # ==================================

        def test_replay_response_is_generic(self):

            self.raised_exception = InvalidRefreshToken(
                "PRIVATE_INVALID_REFRESH_TOKEN"
            )

            ordinary = self.client.get("/auth-error")

            self.raised_exception = (
                RefreshTokenReplayDetected(
                    "PRIVATE_REPLAY_DETECTED"
                )
            )

            replay = self.client.get("/auth-error")

            self.verify_error(
                ordinary, 401, "UNAUTHORIZED"
            )

            self.verify_error(
                replay, 401, "UNAUTHORIZED"
            )

            self.assertEqual(
                ordinary.json(),
                replay.json()
            )

        # ==================================
        # RETRY-AFTER SAFETY
        # ==================================

        def test_invalid_retry_after_is_sanitized(self):

            invalid_values = (
                None,
                True,
                0,
                -10,
                999999999,
                "PRIVATE_SECRET"
            )

            for value in invalid_values:

                self.raised_exception = (
                    LoginRateLimitError(45)
                )

                self.raised_exception.retry_after_seconds = (
                    value
                )

                response = self.client.get(
                    "/auth-error"
                )

                self.verify_error(
                    response, 429, "TOO_MANY_REQUESTS"
                )

                self.assertEqual(
                    response.headers["retry-after"],
                    "60"
                )

        # ==================================
        # SENSITIVE REQUEST PROTECTION
        # ==================================

        def test_sensitive_request_validation_is_sanitized(self):

            response = self.client.post(
                "/login-validation",
                json={
                    "email": "customer@example.com",
                    "password": "PRIVATE_PASSWORD_VALUE",
                    "remember_me": "PRIVATE_INVALID_VALUE",
                    "unexpected": "PRIVATE_EXTRA_FIELD"
                }
            )

            self.verify_error(
                response, 422, "VALIDATION_ERROR"
            )

            self.assertNotIn(
                "customer@example.com",
                response.text
            )

            self.assertNotIn(
                '"input"',
                response.text
            )

            self.assertNotIn(
                '"loc"',
                response.text
            )

        def test_malformed_json_is_sanitized(self):

            response = self.client.post(
                "/login-validation",
                content=(
                    '{"password":"PRIVATE_PASSWORD_VALUE"'
                ),
                headers={
                    "Content-Type": "application/json"
                }
            )

            self.verify_error(
                response, 422, "VALIDATION_ERROR"
            )

        # ==================================
        # RESPONSE HEADER PROTECTION
        # ==================================

        def test_only_allowed_exception_headers_preserved(self):

            response = self.client.get("/header-test")

            self.verify_error(
                response, 429, "TOO_MANY_REQUESTS"
            )

            self.assertEqual(
                response.headers["retry-after"],
                "45"
            )

            self.assertNotIn(
                "x-private-information",
                response.headers
            )

        def test_error_responses_are_not_cached(self):

            routes = (
                "/nonexistent",
                "/unauthorized",
                "/database-failure",
                "/unexpected-failure"
            )

            for route in routes:

                response = self.client.get(route)

                self.assertEqual(
                    response.headers["cache-control"],
                    "no-store"
                )

        def test_unknown_exception_defaults_to_server_error(self):

            self.raised_exception = ValueError(
                "PRIVATE_UNKNOWN_ERROR"
            )

            response = self.client.get("/auth-error")

            self.verify_error(
                response, 500, "INTERNAL_SERVER_ERROR"
            )


    unittest.main(verbosity=2)