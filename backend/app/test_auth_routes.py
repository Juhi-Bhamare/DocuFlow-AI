# DOCUFLOW AI - REGISTRATION API ENDPOINT TESTS

import secrets
import unittest

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from sqlalchemy.exc import (
    OperationalError,
    TimeoutError as DatabaseTimeoutError
)

from .services.api_errors import register_exception_handlers

from .services.pending_registration_service import (
    RegistrationValidationError,
    RegistrationRateLimitError
)

from .services.registration_otp_service import (
    RegistrationOTPUnavailable,
    RegistrationOTPRateLimitError,
    RegistrationOTPDeliveryError
)

from .services.otp_challenge_service import (
    OTPResendCooldownError
)

from .services.account_creation_service import (
    AccountCreationUnavailable,
    AccountCreationPasswordError,
    AccountCreationConflict,
    AccountCreationBusyError
)

from .auth_routes import router

from .services.auth_service_container import (
    AuthenticationServices
)


# ==========================================
# 1. REGISTRATION ENDPOINT TESTS
# ==========================================

class RegistrationEndpointTests(unittest.TestCase):

    def setUp(self):

        self.app = FastAPI(debug=False)

        register_exception_handlers(self.app)

        self.services = MagicMock(
            spec=AuthenticationServices
        )

        self.services.pending_registration = MagicMock()
        self.services.registration_otp = MagicMock()
        self.services.account_creation = MagicMock()

        self.app.state.auth_services = self.services

        self.app.include_router(router)

        self.client = TestClient(
            self.app,
            client=("192.0.2.10", 12345)
        )

        self.addCleanup(self.client.close)

        self.now = datetime.now(timezone.utc)

        self.token = secrets.token_hex(32)

        self.registration_id = uuid4()
        self.challenge_id = uuid4()
        self.user_id = uuid4()

        self.password = "Synthetic-Secure-Password-2026!"

        self.headers = {
            "Authorization": f"Bearer {self.token}"
        }

        self.registration_payload = {
            "full_name": "Synthetic Test User",
            "email": "customer@example.com",
            "phone_number": "+918123456789"
        }

        self.services.pending_registration.start_registration.return_value = (
            SimpleNamespace(
                registration_id=self.registration_id,
                registration_token=self.token,
                expires_at=self.now + timedelta(minutes=30)
            )
        )

        self.services.registration_otp.request_otp.return_value = (
            SimpleNamespace(
                challenge_id=self.challenge_id,
                channel="email",
                expires_at=self.now + timedelta(minutes=5)
            )
        )

        self.services.registration_otp.verify_otp.return_value = (
            SimpleNamespace(
                verified=True,
                remaining_attempts=0
            )
        )

        self.services.account_creation.create_account.return_value = (
            SimpleNamespace(
                user_id=self.user_id,
                created_at=self.now,
                is_active=True
            )
        )

    # ======================================
    # 2. TEST HELPERS
    # ======================================

    def verify_payload(self, **overrides):

        payload = {
            "challenge_id": str(self.challenge_id),
            "channel": "email",
            "code": "012345"
        }

        payload.update(overrides)

        return payload

    def assert_no_store(self, response):

        self.assertEqual(
            response.headers.get("Cache-Control"),
            "no-store"
        )

    # ======================================
    # 3. START REGISTRATION TESTS
    # ======================================

    def test_start_registration_success(self):

        response = self.client.post(
            "/auth/register/start",
            json=self.registration_payload
        )

        self.assertEqual(response.status_code, 201)

        data = response.json()

        self.assertEqual(
            data["registration_token"],
            self.token
        )

        self.assertEqual(
            set(data),
            {"registration_token", "expires_at"}
        )

        self.services.pending_registration.start_registration.assert_called_once_with(
            full_name="Synthetic Test User",
            email="customer@example.com",
            phone_number="+918123456789",
            client_ip="192.0.2.10"
        )

        self.assert_no_store(response)

    def test_missing_registration_field(self):

        payload = dict(self.registration_payload)

        del payload["email"]

        response = self.client.post(
            "/auth/register/start",
            json=payload
        )

        self.assertEqual(response.status_code, 422)

        self.services.pending_registration.start_registration.assert_not_called()

    def test_unexpected_registration_field(self):

        payload = dict(self.registration_payload)

        payload["is_active"] = True

        response = self.client.post(
            "/auth/register/start",
            json=payload
        )

        self.assertEqual(response.status_code, 422)

        self.services.pending_registration.start_registration.assert_not_called()

    def test_oversized_registration_input(self):

        payload = dict(self.registration_payload)

        payload["full_name"] = "a" * 513

        response = self.client.post(
            "/auth/register/start",
            json=payload
        )

        self.assertEqual(response.status_code, 422)

        self.services.pending_registration.start_registration.assert_not_called()

    def test_forwarded_client_ip_is_ignored(self):

        response = self.client.post(
            "/auth/register/start",
            json=self.registration_payload,
            headers={
                "X-Forwarded-For": "198.51.100.50",
                "X-Real-IP": "203.0.113.20"
            }
        )

        self.assertEqual(response.status_code, 201)

        self.services.pending_registration.start_registration.assert_called_once_with(
            full_name="Synthetic Test User",
            email="customer@example.com",
            phone_number="+918123456789",
            client_ip="192.0.2.10"
        )

    # ======================================
    # 4. REQUEST OTP TESTS
    # ======================================

    def test_request_email_otp(self):

        response = self.client.post(
            "/auth/register/otp/request",
            json={"channel": "email"},
            headers=self.headers
        )

        self.assertEqual(response.status_code, 200)

        data = response.json()

        self.assertEqual(
            data["challenge_id"],
            str(self.challenge_id)
        )

        self.assertEqual(data["channel"], "email")

        self.services.registration_otp.request_otp.assert_called_once_with(
            registration_token=self.token,
            channel="email",
            client_ip="192.0.2.10"
        )

        self.assert_no_store(response)

    def test_request_sms_otp(self):

        self.services.registration_otp.request_otp.return_value.channel = (
            "sms"
        )

        response = self.client.post(
            "/auth/register/otp/request",
            json={"channel": "sms"},
            headers=self.headers
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.json()["channel"],
            "sms"
        )

        self.services.registration_otp.request_otp.assert_called_once_with(
            registration_token=self.token,
            channel="sms",
            client_ip="192.0.2.10"
        )

    def test_otp_response_excludes_sensitive_fields(self):

        result = self.services.registration_otp.request_otp.return_value

        result.code = "012345"
        result.otp_digest = "private-digest"
        result.destination = "customer@example.com"

        response = self.client.post(
            "/auth/register/otp/request",
            json={"channel": "email"},
            headers=self.headers
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            set(response.json()),
            {"challenge_id", "channel", "expires_at"}
        )

    def test_invalid_otp_channel(self):

        response = self.client.post(
            "/auth/register/otp/request",
            json={"channel": "whatsapp"},
            headers=self.headers
        )

        self.assertEqual(response.status_code, 422)

        self.services.registration_otp.request_otp.assert_not_called()

    def test_otp_request_requires_bearer_token(self):

        response = self.client.post(
            "/auth/register/otp/request",
            json={"channel": "email"}
        )

        self.assertEqual(response.status_code, 401)

        self.assertEqual(
            response.headers.get("WWW-Authenticate"),
            "Bearer"
        )

        self.services.registration_otp.request_otp.assert_not_called()

    def test_malformed_bearer_token_rejected(self):

        response = self.client.post(
            "/auth/register/otp/request",
            json={"channel": "email"},
            headers={
                "Authorization": "Bearer invalid-token"
            }
        )

        self.assertEqual(response.status_code, 401)

        self.services.registration_otp.request_otp.assert_not_called()

    def test_duplicate_authorization_rejected(self):

        response = self.client.post(
            "/auth/register/otp/request",
            json={"channel": "email"},
            headers=[
                ("Authorization", f"Bearer {self.token}"),
                ("Authorization", f"Bearer {self.token}")
            ]
        )

        self.assertEqual(response.status_code, 401)

        self.services.registration_otp.request_otp.assert_not_called()

    # ======================================
    # 5. VERIFY OTP TESTS
    # ======================================

    def test_successful_otp_verification(self):

        response = self.client.post(
            "/auth/register/otp/verify",
            json=self.verify_payload(),
            headers=self.headers
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.json(),
            {
                "verified": True,
                "remaining_attempts": 0
            }
        )

        self.services.registration_otp.verify_otp.assert_called_once_with(
            registration_token=self.token,
            challenge_id=self.challenge_id,
            channel="email",
            code="012345",
            client_ip="192.0.2.10"
        )

        self.assert_no_store(response)

    def test_incorrect_otp_verification(self):

        self.services.registration_otp.verify_otp.return_value = (
            SimpleNamespace(
                verified=False,
                remaining_attempts=4
            )
        )

        response = self.client.post(
            "/auth/register/otp/verify",
            json=self.verify_payload(code="999999"),
            headers=self.headers
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            response.json(),
            {
                "verified": False,
                "remaining_attempts": 4
            }
        )

        self.assert_no_store(response)

    def test_invalid_otp_format_rejected(self):

        for code in (
            "12345",
            "1234567",
            "abcdef",
            123456,
            None
        ):

            with self.subTest(code=code):

                response = self.client.post(
                    "/auth/register/otp/verify",
                    json=self.verify_payload(code=code),
                    headers=self.headers
                )

                self.assertEqual(response.status_code, 422)

        self.services.registration_otp.verify_otp.assert_not_called()

    def test_invalid_challenge_id_rejected(self):

        response = self.client.post(
            "/auth/register/otp/verify",
            json=self.verify_payload(
                challenge_id="invalid"
            ),
            headers=self.headers
        )

        self.assertEqual(response.status_code, 422)

        self.services.registration_otp.verify_otp.assert_not_called()

    def test_verification_requires_bearer_token(self):

        response = self.client.post(
            "/auth/register/otp/verify",
            json=self.verify_payload()
        )

        self.assertEqual(response.status_code, 401)

        self.services.registration_otp.verify_otp.assert_not_called()

    # ======================================
    # 6. COMPLETE REGISTRATION TESTS
    # ======================================

    def test_successful_account_creation(self):

        response = self.client.post(
            "/auth/register/complete",
            json={"password": self.password},
            headers=self.headers
        )

        self.assertEqual(response.status_code, 201)

        data = response.json()

        self.assertEqual(
            data["user_id"],
            str(self.user_id)
        )

        self.assertTrue(data["is_active"])

        self.services.account_creation.create_account.assert_called_once_with(
            registration_token=self.token,
            password=self.password
        )

        self.assert_no_store(response)

    def test_account_response_excludes_credentials(self):

        result = self.services.account_creation.create_account.return_value

        result.password = self.password
        result.password_hash = "private-password-hash"
        result.registration_token = self.token

        response = self.client.post(
            "/auth/register/complete",
            json={"password": self.password},
            headers=self.headers
        )

        self.assertEqual(response.status_code, 201)

        self.assertEqual(
            set(response.json()),
            {"user_id", "created_at", "is_active"}
        )

        self.assertNotIn(self.password, response.text)
        self.assertNotIn(self.token, response.text)

    def test_missing_password_rejected(self):

        response = self.client.post(
            "/auth/register/complete",
            json={},
            headers=self.headers
        )

        self.assertEqual(response.status_code, 422)

        self.services.account_creation.create_account.assert_not_called()

    def test_invalid_password_input_rejected(self):

        for password in (
            "",
            "a" * 129,
            123456,
            None
        ):

            with self.subTest(password=password):

                response = self.client.post(
                    "/auth/register/complete",
                    json={"password": password},
                    headers=self.headers
                )

                self.assertEqual(response.status_code, 422)

        self.services.account_creation.create_account.assert_not_called()

    def test_password_whitespace_preserved(self):

        password = "  Synthetic Secure Password!  "

        response = self.client.post(
            "/auth/register/complete",
            json={"password": password},
            headers=self.headers
        )

        self.assertEqual(response.status_code, 201)

        self.services.account_creation.create_account.assert_called_once_with(
            registration_token=self.token,
            password=password
        )

    def test_account_creation_requires_bearer_token(self):

        response = self.client.post(
            "/auth/register/complete",
            json={"password": self.password}
        )

        self.assertEqual(response.status_code, 401)

        self.services.account_creation.create_account.assert_not_called()

    def test_client_cannot_override_account_identity(self):

        response = self.client.post(
            "/auth/register/complete",
            json={
                "password": self.password,
                "user_id": str(uuid4()),
                "is_active": True
            },
            headers=self.headers
        )

        self.assertEqual(response.status_code, 422)

        self.services.account_creation.create_account.assert_not_called()

    # ======================================
    # 7. SERVICE AVAILABILITY
    # ======================================

    def test_unavailable_authentication_services(self):

        self.app.state.auth_services = None

        response = self.client.post(
            "/auth/register/start",
            json=self.registration_payload
        )

        self.assertEqual(response.status_code, 503)

        self.services.pending_registration.start_registration.assert_not_called()

    # ======================================
    # 8. OPENAPI SECURITY TESTS
    # ======================================

    def test_registration_routes_in_openapi(self):

        schema = self.app.openapi()

        expected_routes = (
            "/auth/register/start",
            "/auth/register/otp/request",
            "/auth/register/otp/verify",
            "/auth/register/complete"
        )

        for path in expected_routes:

            self.assertIn(path, schema["paths"])

            self.assertIn(
                "post",
                schema["paths"][path]
            )

    def test_registration_security_documented(self):

        schema = self.app.openapi()

        protected_routes = (
            "/auth/register/otp/request",
            "/auth/register/otp/verify",
            "/auth/register/complete"
        )

        for path in protected_routes:

            self.assertIn(
                {"AuthenticationBearer": []},
                schema["paths"][path]["post"]["security"]
            )

        self.assertNotIn(
            "security",
            schema["paths"]["/auth/register/start"]["post"]
        )


# ==========================================
# 9. CENTRALIZED ERROR INTEGRATION TESTS
# ==========================================

class RegistrationErrorIntegrationTests(unittest.TestCase):

    def setUp(self):

        self.app = FastAPI(debug=False)

        register_exception_handlers(self.app)

        self.services = MagicMock(
            spec=AuthenticationServices
        )

        self.services.pending_registration = MagicMock()
        self.services.registration_otp = MagicMock()
        self.services.account_creation = MagicMock()

        self.app.state.auth_services = self.services

        self.app.include_router(router)

        self.client = TestClient(
            self.app,
            client=("192.0.2.10", 12345),
            raise_server_exceptions=False
        )

        self.addCleanup(self.client.close)

        self.token = secrets.token_hex(32)

        self.headers = {
            "Authorization": f"Bearer {self.token}"
        }

        self.password = "PRIVATE_SYNTHETIC_PASSWORD!"

        self.start_payload = {
            "full_name": "Synthetic Test User",
            "email": "customer@example.com",
            "phone_number": "+918123456789"
        }

        self.verify_payload = {
            "challenge_id": str(uuid4()),
            "channel": "email",
            "code": "012345"
        }

    # ======================================
    # SAFE ERROR ASSERTION HELPER
    # ======================================

    def assert_safe_error(
        self,
        response,
        status_code,
        error_code
    ):

        self.assertEqual(
            response.status_code,
            status_code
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

        self.assertEqual(
            data["error"]["code"],
            error_code
        )

        self.assertTrue(
            data["error"]["message"]
        )

        self.assertEqual(
            response.headers.get("Cache-Control"),
            "no-store"
        )

        sensitive_values = (
            "PRIVATE_",
            self.token,
            self.password,
            "customer@example.com",
            "+918123456789",
            "012345"
        )

        for secret in sensitive_values:

            self.assertNotIn(
                secret,
                response.text
            )

    # ======================================
    # SERVICE ERROR TEST HELPER
    # ======================================

    def check_service_error(
        self,
        endpoint,
        exception,
        status_code,
        error_code,
        retry_after=None
    ):

        cases = {
            "start": (
                self.services.pending_registration.start_registration,
                self.start_payload
            ),

            "otp/request": (
                self.services.registration_otp.request_otp,
                {"channel": "email"}
            ),

            "otp/verify": (
                self.services.registration_otp.verify_otp,
                self.verify_payload
            ),

            "complete": (
                self.services.account_creation.create_account,
                {"password": self.password}
            )
        }

        method, payload = cases[endpoint]

        method.side_effect = exception

        response = self.client.post(
            f"/auth/register/{endpoint}",
            json=payload,
            headers=(
                self.headers
                if endpoint != "start"
                else {}
            )
        )

        self.assert_safe_error(
            response,
            status_code,
            error_code
        )

        method.assert_called_once()

        if status_code == 401:

            self.assertEqual(
                response.headers.get("WWW-Authenticate"),
                "Bearer"
            )

        if retry_after is not None:

            self.assertEqual(
                response.headers.get("Retry-After"),
                retry_after
            )

    # ======================================
    # REGISTRATION INITIATION ERRORS
    # ======================================

    def test_registration_validation_error(self):

        self.check_service_error(
            "start",
            RegistrationValidationError(
                "PRIVATE_INPUT"
            ),
            422,
            "VALIDATION_ERROR"
        )

    def test_registration_rate_limit(self):

        self.check_service_error(
            "start",
            RegistrationRateLimitError(45),
            429,
            "TOO_MANY_REQUESTS",
            "45"
        )

    # ======================================
    # OTP AUTHENTICATION ERRORS
    # ======================================

    def test_otp_request_unavailable(self):

        self.check_service_error(
            "otp/request",
            RegistrationOTPUnavailable(
                "PRIVATE_TOKEN"
            ),
            401,
            "UNAUTHORIZED"
        )

    def test_otp_verification_unavailable(self):

        self.check_service_error(
            "otp/verify",
            RegistrationOTPUnavailable(
                "PRIVATE_TOKEN"
            ),
            401,
            "UNAUTHORIZED"
        )

    # ======================================
    # OTP RATE LIMITING ERRORS
    # ======================================

    def test_otp_send_rate_limit(self):

        self.check_service_error(
            "otp/request",
            RegistrationOTPRateLimitError(30),
            429,
            "TOO_MANY_REQUESTS",
            "30"
        )

    def test_otp_verify_rate_limit(self):

        self.check_service_error(
            "otp/verify",
            RegistrationOTPRateLimitError(60),
            429,
            "TOO_MANY_REQUESTS",
            "60"
        )

    def test_otp_resend_cooldown(self):

        self.check_service_error(
            "otp/request",
            OTPResendCooldownError(20),
            429,
            "TOO_MANY_REQUESTS",
            "20"
        )

    # ======================================
    # OTP DELIVERY FAILURE
    # ======================================

    def test_otp_delivery_failure(self):

        self.check_service_error(
            "otp/request",
            RegistrationOTPDeliveryError(
                "PRIVATE_SMTP"
            ),
            503,
            "SERVICE_UNAVAILABLE"
        )

    # ======================================
    # ACCOUNT CREATION ERRORS
    # ======================================

    def test_account_creation_unavailable(self):

        self.check_service_error(
            "complete",
            AccountCreationUnavailable(
                "PRIVATE_STATE"
            ),
            401,
            "UNAUTHORIZED"
        )

    def test_account_password_policy(self):

        self.check_service_error(
            "complete",
            AccountCreationPasswordError(
                "PRIVATE_PASSWORD"
            ),
            422,
            "VALIDATION_ERROR"
        )

    def test_account_conflict(self):

        self.check_service_error(
            "complete",
            AccountCreationConflict(
                "PRIVATE_EMAIL"
            ),
            409,
            "CONFLICT"
        )

    def test_account_hashing_busy(self):

        self.check_service_error(
            "complete",
            AccountCreationBusyError(
                "PRIVATE_HASH"
            ),
            503,
            "SERVICE_UNAVAILABLE",
            "1"
        )

    # ======================================
    # DATABASE FAILURE HANDLING
    # ======================================

    def test_database_unavailable(self):

        self.check_service_error(
            "start",
            OperationalError(
                None,
                None,
                Exception("PRIVATE_DB")
            ),
            503,
            "DATABASE_UNAVAILABLE"
        )

    def test_database_timeout(self):

        self.check_service_error(
            "complete",
            DatabaseTimeoutError(
                "PRIVATE_DB_TIMEOUT"
            ),
            503,
            "DATABASE_UNAVAILABLE"
        )

    # ======================================
    # UNEXPECTED SERVER FAILURE
    # ======================================

    def test_unexpected_failure(self):

        self.check_service_error(
            "otp/verify",
            RuntimeError(
                "PRIVATE_INTERNAL"
            ),
            500,
            "INTERNAL_SERVER_ERROR"
        )

    # ======================================
    # SENSITIVE INPUT PROTECTION
    # ======================================

    def test_sensitive_validation_error(self):

        response = self.client.post(
            "/auth/register/complete",
            json={
                "password": self.password,
                "unexpected": "PRIVATE_EXTRA"
            },
            headers=self.headers
        )

        self.assert_safe_error(
            response,
            422,
            "VALIDATION_ERROR"
        )

        self.services.account_creation.create_account.assert_not_called()

    def test_invalid_otp_input_is_sanitized(self):

        payload = dict(
            self.verify_payload,
            code="PRIVATE_OTP"
        )

        response = self.client.post(
            "/auth/register/otp/verify",
            json=payload,
            headers=self.headers
        )

        self.assert_safe_error(
            response,
            422,
            "VALIDATION_ERROR"
        )

        self.services.registration_otp.verify_otp.assert_not_called()

    def test_missing_bearer_error_is_sanitized(self):

        response = self.client.post(
            "/auth/register/complete",
            json={
                "password": self.password
            }
        )

        self.assert_safe_error(
            response,
            401,
            "UNAUTHORIZED"
        )

        self.assertEqual(
            response.headers.get("WWW-Authenticate"),
            "Bearer"
        )

        self.services.account_creation.create_account.assert_not_called()

    # ======================================
    # RETRY-AFTER HEADER PROTECTION
    # ======================================

    def test_invalid_retry_after_is_sanitized(self):

        exception = RegistrationRateLimitError(45)

        exception.retry_after_seconds = (
            "PRIVATE_HEADER"
        )

        self.check_service_error(
            "start",
            exception,
            429,
            "TOO_MANY_REQUESTS",
            "60"
        )


# ==========================================
# 10. EXECUTE AUTOMATED TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - REGISTRATION API ENDPOINT TESTS")
    print("=" * 65)

    unittest.main(verbosity=2)