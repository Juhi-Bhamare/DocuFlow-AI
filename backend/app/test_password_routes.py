# DOCUFLOW AI - PASSWORD MANAGEMENT API TESTS

import secrets
import unittest

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from sqlalchemy.exc import (
    OperationalError,
    TimeoutError as DatabaseTimeoutError
)

from .auth_routes import router

from .auth_dependencies import get_auth_services

from .services.api_config import APISettings

from .services.api_errors import (
    register_exception_handlers
)

from .services.auth_browser_security import (
    REFRESH_COOKIE_NAME,
    REFRESH_COOKIE_PATH
)

from .services.password_recovery_request_service import (
    RECOVERY_MESSAGE,
    PasswordRecoveryRateLimitError
)

from .services.password_recovery_verification_service import (
    InvalidRecoveryCode,
    RecoveryVerificationRateLimitError
)

from .services.password_reset_service import (
    InvalidPasswordResetToken,
    PasswordResetValidationError,
    PasswordResetRateLimitError,
    PasswordResetBusyError
)

from .services.password_change_service import (
    PasswordChangeValidationError,
    PasswordChangeBusyError
)

from .services.login_credential_service import (
    InvalidLoginCredentials,
    LoginRateLimitError,
    LoginBusyError
)

from .services.access_token_service import (
    InvalidAccessToken
)


# ==========================================
# 1. TEST CONFIGURATION
# ==========================================

API_PREFIX = "/api/v1"

BASE_URL = "http://127.0.0.1:8000"

RECOVERY_REQUEST_URL = (
    f"{API_PREFIX}/auth/password/recovery/request"
)

RECOVERY_VERIFY_URL = (
    f"{API_PREFIX}/auth/password/recovery/verify"
)

PASSWORD_RESET_URL = (
    f"{API_PREFIX}/auth/password/reset"
)

PASSWORD_CHANGE_URL = (
    f"{API_PREFIX}/auth/password/change"
)

RESET_SUCCESS_MESSAGE = (
    "Password reset successfully. "
    "Please log in with your new password."
)

CHANGE_SUCCESS_MESSAGE = (
    "Password changed successfully. "
    "Please log in with your new password."
)

CLIENT_IP = "127.0.0.1"


# ==========================================
# 2. PASSWORD MANAGEMENT TEST SUITE
# ==========================================

class PasswordRouteTests(unittest.TestCase):

    def setUp(self):

        self.app = FastAPI(debug=False)

        self.app.state.settings = APISettings(
            app_env="test"
        )

        register_exception_handlers(
            self.app
        )

        self.app.include_router(
            router,
            prefix=API_PREFIX
        )

        self.services = MagicMock()

        self.app.dependency_overrides[
            get_auth_services
        ] = lambda: self.services

        self.client = TestClient(
            self.app,
            base_url=BASE_URL,
            client=(CLIENT_IP, 12345),
            raise_server_exceptions=False
        )

        self.addCleanup(
            self.client.close
        )

        self.addCleanup(
            self.app.dependency_overrides.clear
        )

        self.email = "customer@example.com"

        self.otp = "012345"

        self.current_password = (
            "Synthetic-Current-Password-2026!"
        )

        self.new_password = (
            "Synthetic-New-Password-2026!"
        )

        self.access_token = secrets.token_hex(32)

        self.refresh_token = secrets.token_hex(32)

        self.reset_token = secrets.token_hex(32)

        self.expires_at = (
            datetime.now(timezone.utc)
            + timedelta(minutes=10)
        )

        self.services.recovery_request.request_recovery.return_value = (
            RECOVERY_MESSAGE
        )

        self.services.recovery_verification.verify_recovery.return_value = (
            SimpleNamespace(
                reset_token=self.reset_token,
                expires_at=self.expires_at
            )
        )

        self.services.password_reset.reset_password.return_value = (
            SimpleNamespace(
                revoked_session_count=3
            )
        )

        self.services.password_change.change_password.return_value = (
            SimpleNamespace(
                revoked_session_count=3
            )
        )


    # ======================================
    # 3. REQUEST HELPERS
    # ======================================

    def post(
        self,
        url,
        payload,
        *,
        include_origin=True,
        access_token=None,
        include_cookie=False,
        extra_headers=None
    ):

        headers = {}

        if include_origin:

            headers["Origin"] = BASE_URL

        if access_token is not None:

            headers["Authorization"] = (
                f"Bearer {access_token}"
            )

        if include_cookie:

            headers["Cookie"] = (
                f"{REFRESH_COOKIE_NAME}="
                f"{self.refresh_token}"
            )

        if extra_headers:

            headers.update(extra_headers)

        return self.client.post(
            url,
            json=payload,
            headers=headers
        )


    def recovery_request(
        self,
        payload=None,
        **kwargs
    ):

        if payload is None:

            payload = {
                "email": self.email
            }

        return self.post(
            RECOVERY_REQUEST_URL,
            payload,
            **kwargs
        )


    def recovery_verify(
        self,
        payload=None,
        **kwargs
    ):

        if payload is None:

            payload = {
                "email": self.email,
                "code": self.otp
            }

        return self.post(
            RECOVERY_VERIFY_URL,
            payload,
            **kwargs
        )


    def reset_password(
        self,
        payload=None,
        **kwargs
    ):

        if payload is None:

            payload = {
                "reset_token": self.reset_token,
                "new_password": self.new_password
            }

        return self.post(
            PASSWORD_RESET_URL,
            payload,
            **kwargs
        )


    def change_password(
        self,
        payload=None,
        *,
        include_access=True,
        access_token=None,
        **kwargs
    ):

        if payload is None:

            payload = {
                "current_password": (
                    self.current_password
                ),
                "new_password": (
                    self.new_password
                )
            }

        supplied_token = None

        if include_access:

            supplied_token = (
                self.access_token
                if access_token is None
                else access_token
            )

        return self.post(
            PASSWORD_CHANGE_URL,
            payload,
            access_token=supplied_token,
            **kwargs
        )


    # ======================================
    # 4. RESPONSE ASSERTION HELPERS
    # ======================================

    def assert_no_store(self, response):

        self.assertEqual(
            response.headers.get(
                "cache-control"
            ),
            "no-store"
        )


    def assert_no_sensitive_values(
        self,
        response,
        *,
        allow_reset_token=False
    ):

        private_values = [
            self.otp,
            self.current_password,
            self.new_password,
            self.access_token,
            self.refresh_token,
            "PRIVATE_INTERNAL_FAILURE"
        ]

        if not allow_reset_token:

            private_values.append(
                self.reset_token
            )

        for value in private_values:

            self.assertNotIn(
                value,
                response.text
            )


    def assert_message(
        self,
        response,
        expected_message
    ):

        self.assertEqual(
            response.status_code,
            200,
            response.text
        )

        self.assertEqual(
            response.json(),
            {
                "message": expected_message
            }
        )

        self.assert_no_store(response)

        self.assert_no_sensitive_values(
            response
        )


    def assert_error(
        self,
        response,
        expected_status,
        expected_code=None
    ):

        self.assertEqual(
            response.status_code,
            expected_status,
            response.text
        )

        data = response.json()

        self.assertEqual(
            set(data),
            {"error"}
        )

        self.assertEqual(
            set(data["error"]),
            {"code", "message"}
        )

        if expected_code is not None:

            self.assertEqual(
                data["error"]["code"],
                expected_code
            )

        self.assertTrue(
            data["error"]["message"]
        )

        self.assert_no_store(response)

        self.assert_no_sensitive_values(
            response
        )

        self.assertNotIn(
            "set-cookie",
            response.headers
        )


    def assert_unauthorized(self, response):

        self.assert_error(
            response,
            401,
            "UNAUTHORIZED"
        )

        self.assertEqual(
            response.headers.get(
                "www-authenticate"
            ),
            "Bearer"
        )


    def assert_rate_limited(
        self,
        response,
        retry_after
    ):

        self.assert_error(
            response,
            429,
            "TOO_MANY_REQUESTS"
        )

        self.assertEqual(
            response.headers.get(
                "retry-after"
            ),
            str(retry_after)
        )


    def assert_cookie_removed(
        self,
        response,
        *,
        secure=False
    ):

        cookies = response.headers.get_list(
            "set-cookie"
        )

        matching = [
            cookie.lower()
            for cookie in cookies

            if cookie.startswith(
                f"{REFRESH_COOKIE_NAME}="
            )
        ]

        self.assertEqual(
            len(matching),
            1
        )

        cookie = matching[0]

        self.assertIn(
            "max-age=0",
            cookie
        )

        self.assertIn(
            f"path={REFRESH_COOKIE_PATH}",
            cookie
        )

        self.assertIn(
            "httponly",
            cookie
        )

        self.assertIn(
            "samesite=strict",
            cookie
        )

        self.assertNotIn(
            "domain=",
            cookie
        )

        if secure:

            self.assertIn(
                "; secure",
                cookie
            )

        else:

            self.assertNotIn(
                "; secure",
                cookie
            )


    def assert_no_cookie(self, response):

        self.assertNotIn(
            "set-cookie",
            response.headers
        )


    # ======================================
    # 5. PASSWORD RECOVERY REQUEST
    # ======================================

    def test_recovery_request_success(self):

        response = self.recovery_request()

        self.assert_message(
            response,
            RECOVERY_MESSAGE
        )

        self.assert_no_cookie(response)

        self.services.recovery_request.request_recovery.assert_called_once_with(
            email=self.email,
            client_ip=CLIENT_IP
        )


    def test_recovery_request_requires_no_access_token(self):

        response = self.recovery_request()

        self.assert_message(
            response,
            RECOVERY_MESSAGE
        )

        self.services.access_tokens.authenticate.assert_not_called()


    def test_recovery_request_unknown_account_generic_response(self):

        known = self.recovery_request()

        unknown = self.recovery_request(
            payload={
                "email": "unknown@example.com"
            }
        )

        self.assert_message(
            known,
            RECOVERY_MESSAGE
        )

        self.assert_message(
            unknown,
            RECOVERY_MESSAGE
        )

        self.assertEqual(
            known.json(),
            unknown.json()
        )


    def test_recovery_request_no_account_identifiers(self):

        response = self.recovery_request()

        self.assert_message(
            response,
            RECOVERY_MESSAGE
        )

        self.assertNotIn(
            self.email,
            response.text
        )

        for key in (
            "user_id",
            "challenge_id",
            "code",
            "destination",
            "email"
        ):

            self.assertNotIn(
                key,
                response.json()
            )


    def test_recovery_request_preserves_existing_cookie(self):

        response = self.recovery_request(
            include_cookie=True
        )

        self.assert_message(
            response,
            RECOVERY_MESSAGE
        )

        self.assert_no_cookie(response)


    def test_recovery_request_missing_email(self):

        response = self.recovery_request(
            payload={}
        )

        self.assert_error(
            response,
            422
        )

        self.services.recovery_request.request_recovery.assert_not_called()


    def test_recovery_request_extra_fields_rejected(self):

        response = self.recovery_request(
            payload={
                "email": self.email,
                "user_id": "forged-user"
            }
        )

        self.assert_error(
            response,
            422
        )

        self.services.recovery_request.request_recovery.assert_not_called()


    def test_recovery_request_rate_limited(self):

        self.services.recovery_request.request_recovery.side_effect = (
            PasswordRecoveryRateLimitError(60)
        )

        response = self.recovery_request()

        self.assert_rate_limited(
            response,
            60
        )


    # ======================================
    # 6. RECOVERY OTP VERIFICATION
    # ======================================

    def test_recovery_verification_success(self):

        response = self.recovery_verify()

        self.assertEqual(
            response.status_code,
            200,
            response.text
        )

        data = response.json()

        self.assertEqual(
            set(data),
            {
                "reset_token",
                "expires_at"
            }
        )

        self.assertEqual(
            data["reset_token"],
            self.reset_token
        )

        parsed_expiration = datetime.fromisoformat(
            data["expires_at"].replace(
                "Z",
                "+00:00"
            )
        )

        self.assertEqual(
            parsed_expiration,
            self.expires_at
        )

        self.assert_no_store(response)

        self.assert_no_sensitive_values(
            response,
            allow_reset_token=True
        )

        self.assert_no_cookie(response)

        self.services.recovery_verification.verify_recovery.assert_called_once_with(
            email=self.email,
            code=self.otp,
            client_ip=CLIENT_IP
        )


    def test_recovery_verification_requires_no_access_token(self):

        response = self.recovery_verify()

        self.assertEqual(
            response.status_code,
            200
        )

        self.services.access_tokens.authenticate.assert_not_called()


    def test_recovery_verification_leading_zero_preserved(self):

        response = self.recovery_verify(
            payload={
                "email": self.email,
                "code": "012345"
            }
        )

        self.assertEqual(
            response.status_code,
            200
        )

        self.services.recovery_verification.verify_recovery.assert_called_once_with(
            email=self.email,
            code="012345",
            client_ip=CLIENT_IP
        )


    def test_recovery_verification_invalid_code(self):

        self.services.recovery_verification.verify_recovery.side_effect = (
            InvalidRecoveryCode(
                "PRIVATE_INTERNAL_FAILURE"
            )
        )

        response = self.recovery_verify()

        self.assert_unauthorized(response)


    def test_recovery_verification_missing_code(self):

        response = self.recovery_verify(
            payload={
                "email": self.email
            }
        )

        self.assert_error(
            response,
            422
        )

        self.services.recovery_verification.verify_recovery.assert_not_called()


    def test_recovery_verification_short_code(self):

        response = self.recovery_verify(
            payload={
                "email": self.email,
                "code": "12345"
            }
        )

        self.assert_error(
            response,
            422
        )

        self.services.recovery_verification.verify_recovery.assert_not_called()


    def test_recovery_verification_non_numeric_code(self):

        response = self.recovery_verify(
            payload={
                "email": self.email,
                "code": "abcdef"
            }
        )

        self.assert_error(
            response,
            422
        )

        self.services.recovery_verification.verify_recovery.assert_not_called()


    def test_recovery_verification_integer_code_rejected(self):

        response = self.recovery_verify(
            payload={
                "email": self.email,
                "code": 123456
            }
        )

        self.assert_error(
            response,
            422
        )

        self.services.recovery_verification.verify_recovery.assert_not_called()


    def test_recovery_verification_extra_fields_rejected(self):

        response = self.recovery_verify(
            payload={
                "email": self.email,
                "code": self.otp,
                "challenge_id": "forged-challenge"
            }
        )

        self.assert_error(
            response,
            422
        )

        self.services.recovery_verification.verify_recovery.assert_not_called()


    def test_recovery_verification_rate_limited(self):

        self.services.recovery_verification.verify_recovery.side_effect = (
            RecoveryVerificationRateLimitError(45)
        )

        response = self.recovery_verify()

        self.assert_rate_limited(
            response,
            45
        )


    # ======================================
    # 7. FORGOTTEN PASSWORD RESET
    # ======================================

    def test_password_reset_success(self):

        response = self.reset_password(
            include_cookie=True
        )

        self.assert_message(
            response,
            RESET_SUCCESS_MESSAGE
        )

        self.assert_cookie_removed(response)

        self.services.password_reset.reset_password.assert_called_once_with(
            reset_token=self.reset_token,
            new_password=self.new_password,
            client_ip=CLIENT_IP
        )


    def test_password_reset_requires_no_access_token(self):

        response = self.reset_password()

        self.assert_message(
            response,
            RESET_SUCCESS_MESSAGE
        )

        self.services.access_tokens.authenticate.assert_not_called()


    def test_password_reset_without_cookie(self):

        response = self.reset_password()

        self.assert_message(
            response,
            RESET_SUCCESS_MESSAGE
        )

        self.assert_cookie_removed(response)


    def test_password_reset_no_internal_identifiers(self):

        response = self.reset_password()

        self.assert_message(
            response,
            RESET_SUCCESS_MESSAGE
        )

        self.assertNotIn(
            "revoked_session_count",
            response.json()
        )

        self.assertNotIn(
            "user_id",
            response.json()
        )


    def test_password_reset_invalid_token(self):

        self.services.password_reset.reset_password.side_effect = (
            InvalidPasswordResetToken(
                "PRIVATE_INTERNAL_FAILURE"
            )
        )

        response = self.reset_password(
            include_cookie=True
        )

        self.assert_unauthorized(response)


    def test_password_reset_invalid_password(self):

        self.services.password_reset.reset_password.side_effect = (
            PasswordResetValidationError(
                "PRIVATE_INTERNAL_FAILURE"
            )
        )

        response = self.reset_password()

        self.assert_error(
            response,
            422,
            "VALIDATION_ERROR"
        )


    def test_password_reset_missing_token(self):

        response = self.reset_password(
            payload={
                "new_password": self.new_password
            }
        )

        self.assert_error(
            response,
            422
        )

        self.services.password_reset.reset_password.assert_not_called()


    def test_password_reset_malformed_token(self):

        response = self.reset_password(
            payload={
                "reset_token": "invalid-token",
                "new_password": self.new_password
            }
        )

        self.assert_error(
            response,
            422
        )

        self.services.password_reset.reset_password.assert_not_called()


    def test_password_reset_missing_password(self):

        response = self.reset_password(
            payload={
                "reset_token": self.reset_token
            }
        )

        self.assert_error(
            response,
            422
        )

        self.services.password_reset.reset_password.assert_not_called()


    def test_password_reset_extra_identity_rejected(self):

        response = self.reset_password(
            payload={
                "reset_token": self.reset_token,
                "new_password": self.new_password,
                "user_id": "forged-user"
            }
        )

        self.assert_error(
            response,
            422
        )

        self.services.password_reset.reset_password.assert_not_called()


    def test_password_reset_rate_limited(self):

        self.services.password_reset.reset_password.side_effect = (
            PasswordResetRateLimitError(120)
        )

        response = self.reset_password()

        self.assert_rate_limited(
            response,
            120
        )


    def test_password_reset_service_busy(self):

        self.services.password_reset.reset_password.side_effect = (
            PasswordResetBusyError(
                "PRIVATE_INTERNAL_FAILURE"
            )
        )

        response = self.reset_password()

        self.assert_error(
            response,
            503,
            "SERVICE_UNAVAILABLE"
        )


    # ======================================
    # 8. AUTHENTICATED PASSWORD CHANGE
    # ======================================

    def test_password_change_success(self):

        response = self.change_password(
            include_cookie=True
        )

        self.assert_message(
            response,
            CHANGE_SUCCESS_MESSAGE
        )

        self.assert_cookie_removed(response)

        self.services.password_change.change_password.assert_called_once_with(
            access_token=self.access_token,
            current_password=self.current_password,
            new_password=self.new_password,
            client_ip=CLIENT_IP
        )


    def test_password_change_without_refresh_cookie(self):

        response = self.change_password()

        self.assert_message(
            response,
            CHANGE_SUCCESS_MESSAGE
        )

        self.assert_cookie_removed(response)


    def test_password_change_missing_access_token(self):

        response = self.change_password(
            include_access=False
        )

        self.assert_unauthorized(response)

        self.services.password_change.change_password.assert_not_called()


    def test_password_change_malformed_access_token(self):

        response = self.change_password(
            access_token="invalid-token"
        )

        self.assert_unauthorized(response)

        self.services.password_change.change_password.assert_not_called()


    def test_password_change_wrong_authorization_scheme(self):

        response = self.change_password(
            extra_headers={
                "Authorization": (
                    f"Basic {self.access_token}"
                )
            }
        )

        self.assert_unauthorized(response)

        self.services.password_change.change_password.assert_not_called()


    def test_password_change_invalid_access_token(self):

        self.services.password_change.change_password.side_effect = (
            InvalidAccessToken(
                "PRIVATE_INTERNAL_FAILURE"
            )
        )

        response = self.change_password(
            include_cookie=True
        )

        self.assert_unauthorized(response)


    def test_password_change_incorrect_current_password(self):

        self.services.password_change.change_password.side_effect = (
            InvalidLoginCredentials(
                "PRIVATE_INTERNAL_FAILURE"
            )
        )

        response = self.change_password()

        self.assert_unauthorized(response)


    def test_password_change_invalid_new_password(self):

        self.services.password_change.change_password.side_effect = (
            PasswordChangeValidationError(
                "PRIVATE_INTERNAL_FAILURE"
            )
        )

        response = self.change_password()

        self.assert_error(
            response,
            422,
            "VALIDATION_ERROR"
        )


    def test_password_change_same_password_rejected(self):

        self.services.password_change.change_password.side_effect = (
            PasswordChangeValidationError(
                "New password must differ."
            )
        )

        response = self.change_password(
            payload={
                "current_password": (
                    self.current_password
                ),
                "new_password": (
                    self.current_password
                )
            }
        )

        self.assert_error(
            response,
            422,
            "VALIDATION_ERROR"
        )


    def test_password_change_missing_current_password(self):

        response = self.change_password(
            payload={
                "new_password": self.new_password
            }
        )

        self.assert_error(
            response,
            422
        )

        self.services.password_change.change_password.assert_not_called()


    def test_password_change_missing_new_password(self):

        response = self.change_password(
            payload={
                "current_password": (
                    self.current_password
                )
            }
        )

        self.assert_error(
            response,
            422
        )

        self.services.password_change.change_password.assert_not_called()


    def test_password_change_forged_identity_rejected(self):

        response = self.change_password(
            payload={
                "current_password": (
                    self.current_password
                ),
                "new_password": self.new_password,
                "user_id": "forged-user"
            }
        )

        self.assert_error(
            response,
            422
        )

        self.services.password_change.change_password.assert_not_called()


    def test_password_change_cookie_cannot_replace_access_token(self):

        response = self.change_password(
            include_access=False,
            include_cookie=True
        )

        self.assert_unauthorized(response)

        self.services.password_change.change_password.assert_not_called()


    def test_password_change_duplicate_authorization_rejected(self):

        response = self.client.post(
            PASSWORD_CHANGE_URL,
            json={
                "current_password": (
                    self.current_password
                ),
                "new_password": self.new_password
            },
            headers=[
                (
                    "Origin",
                    BASE_URL
                ),
                (
                    "Authorization",
                    f"Bearer {self.access_token}"
                ),
                (
                    "Authorization",
                    f"Bearer {self.access_token}"
                )
            ]
        )

        self.assert_unauthorized(response)

        self.services.password_change.change_password.assert_not_called()


    def test_password_change_rate_limited(self):

        self.services.password_change.change_password.side_effect = (
            LoginRateLimitError(90)
        )

        response = self.change_password()

        self.assert_rate_limited(
            response,
            90
        )


    def test_password_change_service_busy(self):

        self.services.password_change.change_password.side_effect = (
            PasswordChangeBusyError(
                "PRIVATE_INTERNAL_FAILURE"
            )
        )

        response = self.change_password()

        self.assert_error(
            response,
            503,
            "SERVICE_UNAVAILABLE"
        )


    def test_password_change_credential_service_busy(self):

        self.services.password_change.change_password.side_effect = (
            LoginBusyError(
                "PRIVATE_INTERNAL_FAILURE"
            )
        )

        response = self.change_password()

        self.assert_error(
            response,
            503,
            "SERVICE_UNAVAILABLE"
        )


    # ======================================
    # 9. BROWSER SECURITY
    # ======================================

    def password_endpoints(self):

        return [
            (
                self.recovery_request,
                self.services.recovery_request.request_recovery
            ),
            (
                self.recovery_verify,
                self.services.recovery_verification.verify_recovery
            ),
            (
                self.reset_password,
                self.services.password_reset.reset_password
            ),
            (
                self.change_password,
                self.services.password_change.change_password
            )
        ]


    def test_all_endpoints_require_origin(self):

        for request, service in self.password_endpoints():

            with self.subTest(
                endpoint=request.__name__
            ):

                response = request(
                    include_origin=False
                )

                self.assert_error(
                    response,
                    403,
                    "FORBIDDEN"
                )

                service.assert_not_called()


    def test_all_endpoints_reject_untrusted_origin(self):

        for request, service in self.password_endpoints():

            with self.subTest(
                endpoint=request.__name__
            ):

                response = request(
                    extra_headers={
                        "Origin": (
                            "https://untrusted.example"
                        )
                    }
                )

                self.assert_error(
                    response,
                    403,
                    "FORBIDDEN"
                )

                service.assert_not_called()


    def test_all_endpoints_reject_cross_site_requests(self):

        for request, service in self.password_endpoints():

            with self.subTest(
                endpoint=request.__name__
            ):

                response = request(
                    extra_headers={
                        "Sec-Fetch-Site": (
                            "cross-site"
                        )
                    }
                )

                self.assert_error(
                    response,
                    403,
                    "FORBIDDEN"
                )

                service.assert_not_called()


    def test_all_endpoints_accept_trusted_frontend(self):

        for request, service in self.password_endpoints():

            with self.subTest(
                endpoint=request.__name__
            ):

                response = request(
                    extra_headers={
                        "Origin": (
                            "http://127.0.0.1:5173"
                        )
                    }
                )

                self.assertEqual(
                    response.status_code,
                    200,
                    response.text
                )

                service.assert_called_once()


    def test_forwarded_ip_cannot_override_client_identity(self):

        response = self.recovery_request(
            extra_headers={
                "X-Forwarded-For": "192.0.2.20",
                "X-Real-IP": "192.0.2.30"
            }
        )

        self.assert_message(
            response,
            RECOVERY_MESSAGE
        )

        self.services.recovery_request.request_recovery.assert_called_once_with(
            email=self.email,
            client_ip=CLIENT_IP
        )


    def test_password_reset_https_cookie_removal(self):

        with TestClient(
            self.app,
            base_url="https://localhost",
            client=(CLIENT_IP, 12345),
            raise_server_exceptions=False
        ) as client:

            response = client.post(
                PASSWORD_RESET_URL,
                json={
                    "reset_token": self.reset_token,
                    "new_password": self.new_password
                },
                headers={
                    "Origin": "https://localhost"
                }
            )

        self.assert_message(
            response,
            RESET_SUCCESS_MESSAGE
        )

        self.assert_cookie_removed(
            response,
            secure=True
        )


    def test_password_change_https_cookie_removal(self):

        with TestClient(
            self.app,
            base_url="https://localhost",
            client=(CLIENT_IP, 12345),
            raise_server_exceptions=False
        ) as client:

            response = client.post(
                PASSWORD_CHANGE_URL,
                json={
                    "current_password": (
                        self.current_password
                    ),
                    "new_password": self.new_password
                },
                headers={
                    "Origin": "https://localhost",
                    "Authorization": (
                        f"Bearer {self.access_token}"
                    )
                }
            )

        self.assert_message(
            response,
            CHANGE_SUCCESS_MESSAGE
        )

        self.assert_cookie_removed(
            response,
            secure=True
        )


    # ======================================
    # 10. DATABASE FAILURE HANDLING
    # ======================================

    def test_all_endpoints_database_unavailable(self):

        for request, service in self.password_endpoints():

            with self.subTest(
                endpoint=request.__name__
            ):

                service.side_effect = OperationalError(
                    None,
                    None,
                    Exception(
                        "PRIVATE_INTERNAL_FAILURE"
                    )
                )

                response = request(
                    include_cookie=True
                )

                self.assert_error(
                    response,
                    503,
                    "DATABASE_UNAVAILABLE"
                )


    def test_all_endpoints_database_timeout(self):

        for request, service in self.password_endpoints():

            with self.subTest(
                endpoint=request.__name__
            ):

                service.side_effect = DatabaseTimeoutError(
                    "PRIVATE_INTERNAL_FAILURE"
                )

                response = request(
                    include_cookie=True
                )

                self.assert_error(
                    response,
                    503,
                    "DATABASE_UNAVAILABLE"
                )


    def test_all_endpoints_unexpected_failure(self):

        for request, service in self.password_endpoints():

            with self.subTest(
                endpoint=request.__name__
            ):

                service.side_effect = RuntimeError(
                    "PRIVATE_INTERNAL_FAILURE"
                )

                response = request(
                    include_cookie=True
                )

                self.assert_error(
                    response,
                    500,
                    "INTERNAL_SERVER_ERROR"
                )


    # ======================================
    # 11. HTTP CLIENT COOKIE BEHAVIOR
    # ======================================

    def test_successful_password_reset_removes_cookie_jar(self):

        self.client.cookies.set(
            REFRESH_COOKIE_NAME,
            self.refresh_token,
            domain="127.0.0.1",
            path=REFRESH_COOKIE_PATH
        )

        response = self.reset_password()

        self.assert_message(
            response,
            RESET_SUCCESS_MESSAGE
        )

        self.assertIsNone(
            self.client.cookies.get(
                REFRESH_COOKIE_NAME
            )
        )


    def test_successful_password_change_removes_cookie_jar(self):

        self.client.cookies.set(
            REFRESH_COOKIE_NAME,
            self.refresh_token,
            domain="127.0.0.1",
            path=REFRESH_COOKIE_PATH
        )

        response = self.change_password()

        self.assert_message(
            response,
            CHANGE_SUCCESS_MESSAGE
        )

        self.assertIsNone(
            self.client.cookies.get(
                REFRESH_COOKIE_NAME
            )
        )


    def test_failed_password_reset_preserves_cookie_jar(self):

        self.client.cookies.set(
            REFRESH_COOKIE_NAME,
            self.refresh_token,
            domain="127.0.0.1",
            path=REFRESH_COOKIE_PATH
        )

        self.services.password_reset.reset_password.side_effect = (
            InvalidPasswordResetToken(
                "PRIVATE_INTERNAL_FAILURE"
            )
        )

        response = self.reset_password()

        self.assert_unauthorized(response)

        self.assertEqual(
            self.client.cookies.get(
                REFRESH_COOKIE_NAME
            ),
            self.refresh_token
        )


    def test_failed_password_change_preserves_cookie_jar(self):

        self.client.cookies.set(
            REFRESH_COOKIE_NAME,
            self.refresh_token,
            domain="127.0.0.1",
            path=REFRESH_COOKIE_PATH
        )

        self.services.password_change.change_password.side_effect = (
            InvalidLoginCredentials(
                "PRIVATE_INTERNAL_FAILURE"
            )
        )

        response = self.change_password()

        self.assert_unauthorized(response)

        self.assertEqual(
            self.client.cookies.get(
                REFRESH_COOKIE_NAME
            ),
            self.refresh_token
        )


    # ======================================
    # 12. HTTP METHODS AND OPENAPI
    # ======================================

    def endpoint_urls(self):

        return (
            RECOVERY_REQUEST_URL,
            RECOVERY_VERIFY_URL,
            PASSWORD_RESET_URL,
            PASSWORD_CHANGE_URL
        )


    def test_password_endpoints_reject_get_requests(self):

        for url in self.endpoint_urls():

            with self.subTest(url=url):

                response = self.client.get(
                    url
                )

                self.assert_error(
                    response,
                    405,
                    "METHOD_NOT_ALLOWED"
                )


    def test_openapi_password_endpoints_registered(self):

        response = self.client.get(
            "/openapi.json"
        )

        self.assertEqual(
            response.status_code,
            200
        )

        paths = response.json()["paths"]

        for url in self.endpoint_urls():

            self.assertIn(
                url,
                paths
            )

            self.assertIn(
                "post",
                paths[url]
            )

            self.assertIn(
                "requestBody",
                paths[url]["post"]
            )


    def test_openapi_recovery_response_schema(self):

        response = self.client.get(
            "/openapi.json"
        )

        self.assertEqual(
            response.status_code,
            200
        )

        schemas = (
            response.json()
            ["components"]
            ["schemas"]
        )

        schema = schemas[
            "PasswordRecoveryVerifyResponse"
        ]

        self.assertEqual(
            set(schema["properties"]),
            {
                "reset_token",
                "expires_at"
            }
        )


    def test_openapi_password_message_response_schema(self):

        response = self.client.get(
            "/openapi.json"
        )

        self.assertEqual(
            response.status_code,
            200
        )

        schema = (
            response.json()
            ["components"]
            ["schemas"]
            ["AuthMessageResponse"]
        )

        self.assertEqual(
            set(schema["properties"]),
            {"message"}
        )


# ==========================================
# 13. EXECUTE AUTOMATED TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)

    print(
        "DOCUFLOW AI - PASSWORD MANAGEMENT API TESTS"
    )

    print("=" * 65)

    unittest.main(
        verbosity=2
    )