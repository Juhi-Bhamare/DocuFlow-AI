# DOCUFLOW AI - LOGIN API TESTS

import re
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

from .auth_routes import router

from .auth_dependencies import (
    get_auth_services
)

from .services.api_config import APISettings

from .services.api_errors import (
    register_exception_handlers
)

from .services.auth_session_service import (
    AuthSessionResult
)

from .services.auth_browser_security import (
    REFRESH_COOKIE_NAME,
    REFRESH_COOKIE_PATH
)

from .services.login_credential_service import (
    InvalidLoginCredentials,
    LoginRateLimitError,
    LoginBusyError
)


# ==========================================
# 1. LOGIN API TEST CONFIGURATION
# ==========================================

LOGIN_PATH = "/api/v1/auth/login"

TEST_ORIGIN = "http://127.0.0.1:8000"

TEST_CLIENT_IP = "127.0.0.1"

TEST_EMAIL = "customer@example.com"

TEST_PASSWORD = "Synthetic-Secure-Password-2026!"


# ==========================================
# 2. LOGIN API TEST SUITE
# ==========================================

class LoginRouteTests(unittest.TestCase):

    def setUp(self):

        self.application = FastAPI(
            debug=False
        )

        self.application.state.settings = (
            APISettings(
                app_env="test"
            )
        )

        self.services = MagicMock()

        self.application.state.auth_services = (
            self.services
        )

        self.application.dependency_overrides[
            get_auth_services
        ] = lambda: self.services

        register_exception_handlers(
            self.application
        )

        self.application.include_router(
            router,
            prefix="/api/v1"
        )

        self.user_id = uuid4()

        self.session_id = uuid4()

        self.access_token = secrets.token_hex(32)

        self.refresh_token = secrets.token_hex(32)

        self.now = datetime.now(
            timezone.utc
        )

        self.access_expires_at = (
            self.now + timedelta(minutes=15)
        )

        self.session_expires_at = (
            self.now + timedelta(hours=24)
        )

        self.services.sessions.login.side_effect = (
            self.build_session_result
        )

        self.client = TestClient(
            self.application,
            base_url=TEST_ORIGIN,
            client=(TEST_CLIENT_IP, 12345),
            raise_server_exceptions=False
        )

        self.addCleanup(
            self.client.close
        )

        self.headers = {
            "Origin": TEST_ORIGIN
        }

        self.payload = {
            "email": TEST_EMAIL,
            "password": TEST_PASSWORD
        }

    # ======================================
    # 3. TEST HELPERS
    # ======================================

    def build_session_result(self, **arguments):

        remember_me = arguments.get(
            "remember_me",
            False
        )

        expiration = (
            self.now + timedelta(days=7)
            if remember_me
            else self.session_expires_at
        )

        return AuthSessionResult(
            user_id=self.user_id,
            session_id=self.session_id,
            access_token=self.access_token,
            refresh_token=self.refresh_token,
            access_expires_at=self.access_expires_at,
            session_expires_at=expiration,
            remember_me=remember_me
        )

    def login(
        self,
        *,
        payload=None,
        headers=None
    ):

        return self.client.post(
            LOGIN_PATH,
            json=(
                self.payload
                if payload is None
                else payload
            ),
            headers=(
                self.headers
                if headers is None
                else headers
            )
        )

    def assert_login_error(
        self,
        response,
        expected_status,
        expected_code
    ):

        self.assertEqual(
            response.status_code,
            expected_status,
            response.text
        )

        data = response.json()

        self.assertEqual(
            data["error"]["code"],
            expected_code
        )

        self.assertTrue(
            data["error"]["message"]
        )

        self.assertEqual(
            response.headers.get(
                "cache-control"
            ),
            "no-store"
        )

        self.assertNotIn(
            "set-cookie",
            response.headers
        )

        self.assertNotIn(
            TEST_PASSWORD,
            response.text
        )

        self.assertNotIn(
            self.access_token,
            response.text
        )

        self.assertNotIn(
            self.refresh_token,
            response.text
        )

        self.assertNotIn(
            "PRIVATE_",
            response.text
        )

    # ======================================
    # 4. SUCCESSFUL LOGIN TESTS
    # ======================================

    def test_successful_login(self):

        response = self.login()

        self.assertEqual(
            response.status_code,
            200,
            response.text
        )

        data = response.json()

        self.assertEqual(
            data["user_id"],
            str(self.user_id)
        )

        self.assertEqual(
            data["session_id"],
            str(self.session_id)
        )

        self.assertEqual(
            data["access_token"],
            self.access_token
        )

        self.assertEqual(
            data["token_type"],
            "bearer"
        )

        self.assertFalse(
            data["remember_me"]
        )

    def test_login_service_called_correctly(self):

        response = self.login()

        self.assertEqual(
            response.status_code,
            200,
            response.text
        )

        self.services.sessions.login.assert_called_once_with(
            email=TEST_EMAIL,
            password=TEST_PASSWORD,
            client_ip=TEST_CLIENT_IP,
            remember_me=False
        )

    def test_remember_me_login(self):

        response = self.login(
            payload={
                **self.payload,
                "remember_me": True
            }
        )

        self.assertEqual(
            response.status_code,
            200,
            response.text
        )

        self.assertTrue(
            response.json()["remember_me"]
        )

        self.services.sessions.login.assert_called_once_with(
            email=TEST_EMAIL,
            password=TEST_PASSWORD,
            client_ip=TEST_CLIENT_IP,
            remember_me=True
        )

    def test_response_expiration_values(self):

        response = self.login()

        self.assertEqual(
            response.status_code,
            200,
            response.text
        )

        data = response.json()

        access_expiration = datetime.fromisoformat(
            data["access_expires_at"].replace(
                "Z",
                "+00:00"
            )
        )

        session_expiration = datetime.fromisoformat(
            data["session_expires_at"].replace(
                "Z",
                "+00:00"
            )
        )

        self.assertEqual(
            access_expiration,
            self.access_expires_at
        )

        self.assertEqual(
            session_expiration,
            self.session_expires_at
        )

    def test_login_response_not_cached(self):

        response = self.login()

        self.assertEqual(
            response.status_code,
            200,
            response.text
        )

        self.assertEqual(
            response.headers["cache-control"],
            "no-store"
        )

    # ======================================
    # 5. TOKEN AND COOKIE SECURITY
    # ======================================

    def test_refresh_token_not_in_json(self):

        response = self.login()

        self.assertEqual(
            response.status_code,
            200,
            response.text
        )

        data = response.json()

        self.assertNotIn(
            "refresh_token",
            data
        )

        self.assertNotIn(
            self.refresh_token,
            response.text
        )

        self.assertNotIn(
            "password_hash",
            data
        )

        self.assertNotIn(
            "password",
            data
        )

    def test_exact_public_response_fields(self):

        response = self.login()

        self.assertEqual(
            response.status_code,
            200,
            response.text
        )

        self.assertEqual(
            set(response.json()),
            {
                "user_id",
                "session_id",
                "access_token",
                "token_type",
                "access_expires_at",
                "session_expires_at",
                "remember_me"
            }
        )

    def test_refresh_cookie_issued(self):

        response = self.login()

        self.assertEqual(
            response.status_code,
            200,
            response.text
        )

        cookie = response.headers[
            "set-cookie"
        ]

        self.assertIn(
            f"{REFRESH_COOKIE_NAME}={self.refresh_token}",
            cookie
        )

        self.assertEqual(
            self.client.cookies.get(
                REFRESH_COOKIE_NAME
            ),
            self.refresh_token
        )

        self.assertNotIn(
            self.access_token,
            cookie
        )

    def test_refresh_cookie_security_attributes(self):

        response = self.login()

        self.assertEqual(
            response.status_code,
            200,
            response.text
        )

        cookie = response.headers[
            "set-cookie"
        ].lower()

        self.assertIn(
            "httponly",
            cookie
        )

        self.assertIn(
            "samesite=strict",
            cookie
        )

        self.assertIn(
            f"path={REFRESH_COOKIE_PATH}",
            cookie
        )

        self.assertNotIn(
            "domain=",
            cookie
        )

    def test_standard_login_uses_session_cookie(self):

        response = self.login()

        self.assertEqual(
            response.status_code,
            200,
            response.text
        )

        cookie = response.headers[
            "set-cookie"
        ].lower()

        self.assertNotIn(
            "max-age=",
            cookie
        )

        self.assertNotIn(
            "expires=",
            cookie
        )

    def test_remember_me_cookie_is_persistent(self):

        response = self.login(
            payload={
                **self.payload,
                "remember_me": True
            }
        )

        self.assertEqual(
            response.status_code,
            200,
            response.text
        )

        cookie = response.headers[
            "set-cookie"
        ]

        match = re.search(
            r"Max-Age=(\d+)",
            cookie,
            re.IGNORECASE
        )

        self.assertIsNotNone(match)

        max_age = int(
            match.group(1)
        )

        self.assertGreater(
            max_age,
            0
        )

        self.assertLessEqual(
            max_age,
            604800
        )

    def test_https_cookie_has_secure_attribute(self):

        with TestClient(
            self.application,
            base_url="https://127.0.0.1:8000",
            client=(TEST_CLIENT_IP, 12345),
            raise_server_exceptions=False
        ) as client:

            response = client.post(
                LOGIN_PATH,
                json=self.payload,
                headers={
                    "Origin":
                        "https://127.0.0.1:8000"
                }
            )

        self.assertEqual(
            response.status_code,
            200,
            response.text
        )

        self.assertIn(
            "; secure",
            response.headers[
                "set-cookie"
            ].lower()
        )

    # ======================================
    # 6. INVALID CREDENTIALS
    # ======================================

    def test_incorrect_password(self):

        self.services.sessions.login.side_effect = (
            InvalidLoginCredentials(
                "PRIVATE_INVALID_PASSWORD"
            )
        )

        response = self.login()

        self.assert_login_error(
            response,
            401,
            "UNAUTHORIZED"
        )

        self.assertEqual(
            response.headers[
                "www-authenticate"
            ],
            "Bearer"
        )

    def test_account_enumeration_protection(self):

        private_messages = (
            "PRIVATE_UNKNOWN_ACCOUNT",
            "PRIVATE_WRONG_PASSWORD",
            "PRIVATE_INACTIVE_ACCOUNT",
            "PRIVATE_UNVERIFIED_EMAIL",
            "PRIVATE_UNVERIFIED_PHONE"
        )

        responses = []

        for message in private_messages:

            self.services.sessions.login.side_effect = (
                InvalidLoginCredentials(
                    message
                )
            )

            response = self.login()

            self.assert_login_error(
                response,
                401,
                "UNAUTHORIZED"
            )

            responses.append(
                response.json()
            )

        for data in responses:

            self.assertEqual(
                data,
                responses[0]
            )

    # ======================================
    # 7. REQUEST VALIDATION
    # ======================================

    def test_missing_email_rejected(self):

        response = self.login(
            payload={
                "password": TEST_PASSWORD
            }
        )

        self.assert_login_error(
            response,
            422,
            "VALIDATION_ERROR"
        )

        self.services.sessions.login.assert_not_called()

    def test_missing_password_rejected(self):

        response = self.login(
            payload={
                "email": TEST_EMAIL
            }
        )

        self.assert_login_error(
            response,
            422,
            "VALIDATION_ERROR"
        )

        self.services.sessions.login.assert_not_called()

    def test_invalid_password_values_rejected(self):

        for password in (
            "",
            None,
            123456,
            "a" * 129
        ):

            with self.subTest(
                password_type=type(password).__name__
            ):

                response = self.login(
                    payload={
                        "email": TEST_EMAIL,
                        "password": password
                    }
                )

                self.assert_login_error(
                    response,
                    422,
                    "VALIDATION_ERROR"
                )

        self.services.sessions.login.assert_not_called()

    def test_remember_me_requires_strict_boolean(self):

        for value in (
            "true",
            "false",
            1,
            0,
            None
        ):

            with self.subTest(value=value):

                response = self.login(
                    payload={
                        **self.payload,
                        "remember_me": value
                    }
                )

                self.assert_login_error(
                    response,
                    422,
                    "VALIDATION_ERROR"
                )

        self.services.sessions.login.assert_not_called()

    def test_unexpected_fields_rejected(self):

        response = self.login(
            payload={
                **self.payload,
                "user_id": str(uuid4()),
                "is_admin": True
            }
        )

        self.assert_login_error(
            response,
            422,
            "VALIDATION_ERROR"
        )

        self.services.sessions.login.assert_not_called()

    def test_password_whitespace_preserved(self):

        password = "  Synthetic Password!  "

        response = self.login(
            payload={
                "email": TEST_EMAIL,
                "password": password
            }
        )

        self.assertEqual(
            response.status_code,
            200,
            response.text
        )

        self.services.sessions.login.assert_called_once_with(
            email=TEST_EMAIL,
            password=password,
            client_ip=TEST_CLIENT_IP,
            remember_me=False
        )

    def test_malformed_json_rejected(self):

        response = self.client.post(
            LOGIN_PATH,
            content=(
                '{"password":"PRIVATE_PASSWORD"'
            ),
            headers={
                **self.headers,
                "Content-Type": "application/json"
            }
        )

        self.assert_login_error(
            response,
            422,
            "VALIDATION_ERROR"
        )

        self.services.sessions.login.assert_not_called()

    # ======================================
    # 8. RATE LIMITING AND CAPACITY
    # ======================================

    def test_login_rate_limit(self):

        self.services.sessions.login.side_effect = (
            LoginRateLimitError(45)
        )

        response = self.login()

        self.assert_login_error(
            response,
            429,
            "TOO_MANY_REQUESTS"
        )

        self.assertEqual(
            response.headers[
                "retry-after"
            ],
            "45"
        )

    def test_login_busy(self):

        self.services.sessions.login.side_effect = (
            LoginBusyError(
                "PRIVATE_HASHING_CAPACITY"
            )
        )

        response = self.login()

        self.assert_login_error(
            response,
            503,
            "SERVICE_UNAVAILABLE"
        )

        self.assertEqual(
            response.headers[
                "retry-after"
            ],
            "1"
        )

    # ======================================
    # 9. CSRF PROTECTION
    # ======================================

    def test_missing_origin_rejected(self):

        response = self.login(
            headers={}
        )

        self.assert_login_error(
            response,
            403,
            "FORBIDDEN"
        )

        self.services.sessions.login.assert_not_called()

    def test_untrusted_origin_rejected(self):

        response = self.login(
            headers={
                "Origin":
                    "https://untrusted.example"
            }
        )

        self.assert_login_error(
            response,
            403,
            "FORBIDDEN"
        )

        self.services.sessions.login.assert_not_called()

    def test_null_origin_rejected(self):

        response = self.login(
            headers={
                "Origin": "null"
            }
        )

        self.assert_login_error(
            response,
            403,
            "FORBIDDEN"
        )

        self.services.sessions.login.assert_not_called()

    def test_duplicate_origins_rejected(self):

        response = self.client.post(
            LOGIN_PATH,
            json=self.payload,
            headers=[
                ("Origin", TEST_ORIGIN),
                ("Origin", TEST_ORIGIN)
            ]
        )

        self.assert_login_error(
            response,
            403,
            "FORBIDDEN"
        )

        self.services.sessions.login.assert_not_called()

    def test_cross_site_request_rejected(self):

        response = self.login(
            headers={
                "Origin": TEST_ORIGIN,
                "Sec-Fetch-Site": "cross-site"
            }
        )

        self.assert_login_error(
            response,
            403,
            "FORBIDDEN"
        )

        self.services.sessions.login.assert_not_called()

    def test_trusted_local_frontend_allowed(self):

        response = self.login(
            headers={
                "Origin":
                    "http://127.0.0.1:5173",
                "Sec-Fetch-Site": "same-site"
            }
        )

        self.assertEqual(
            response.status_code,
            200,
            response.text
        )

        self.services.sessions.login.assert_called_once()

    # ======================================
    # 10. TRANSPORT SECURITY
    # ======================================

    def test_nonlocal_hostname_rejected(self):

        with TestClient(
            self.application,
            base_url="http://example.com",
            client=("192.0.2.10", 12345),
            raise_server_exceptions=False
        ) as client:

            response = client.post(
                LOGIN_PATH,
                json=self.payload,
                headers={
                    "Origin": "http://example.com"
                }
            )

        self.assert_login_error(
            response,
            403,
            "FORBIDDEN"
        )

        self.services.sessions.login.assert_not_called()

    def test_nonlocal_http_peer_rejected(self):

        with TestClient(
            self.application,
            base_url=TEST_ORIGIN,
            client=("192.0.2.10", 12345),
            raise_server_exceptions=False
        ) as client:

            response = client.post(
                LOGIN_PATH,
                json=self.payload,
                headers=self.headers
            )

        self.assert_login_error(
            response,
            403,
            "FORBIDDEN"
        )

        self.services.sessions.login.assert_not_called()

    def test_forwarded_ip_does_not_override_peer(self):

        response = self.login(
            headers={
                **self.headers,
                "X-Forwarded-For":
                    "192.0.2.200"
            }
        )

        self.assertEqual(
            response.status_code,
            200,
            response.text
        )

        self.services.sessions.login.assert_called_once_with(
            email=TEST_EMAIL,
            password=TEST_PASSWORD,
            client_ip=TEST_CLIENT_IP,
            remember_me=False
        )

    # ======================================
    # 11. DATABASE AND SERVER FAILURES
    # ======================================

    def test_database_unavailable(self):

        self.services.sessions.login.side_effect = (
            OperationalError(
                None,
                None,
                Exception(
                    "PRIVATE_DATABASE_CREDENTIAL"
                )
            )
        )

        response = self.login()

        self.assert_login_error(
            response,
            503,
            "DATABASE_UNAVAILABLE"
        )

    def test_database_timeout(self):

        self.services.sessions.login.side_effect = (
            DatabaseTimeoutError(
                "PRIVATE_DATABASE_TIMEOUT"
            )
        )

        response = self.login()

        self.assert_login_error(
            response,
            503,
            "DATABASE_UNAVAILABLE"
        )

    def test_unexpected_service_failure(self):

        self.services.sessions.login.side_effect = (
            RuntimeError(
                "PRIVATE_INTERNAL_FAILURE"
            )
        )

        response = self.login()

        self.assert_login_error(
            response,
            500,
            "INTERNAL_SERVER_ERROR"
        )

    # ======================================
    # 12. APPLICATION CONFIGURATION
    # ======================================

    def test_missing_api_settings_rejected(self):

        del self.application.state.settings

        response = self.login()

        self.assert_login_error(
            response,
            503,
            "SERVICE_UNAVAILABLE"
        )

        self.services.sessions.login.assert_not_called()

    def test_invalid_api_settings_rejected(self):

        self.application.state.settings = (
            SimpleNamespace(
                app_env="test"
            )
        )

        response = self.login()

        self.assert_login_error(
            response,
            503,
            "SERVICE_UNAVAILABLE"
        )

        self.services.sessions.login.assert_not_called()

    # ======================================
    # 13. INVALID INTERNAL SERVICE RESULTS
    # ======================================

    def test_invalid_access_token_result_rejected(self):

        self.services.sessions.login.side_effect = None

        self.services.sessions.login.return_value = (
            AuthSessionResult(
                user_id=self.user_id,
                session_id=self.session_id,
                access_token="invalid-access-token",
                refresh_token=self.refresh_token,
                access_expires_at=self.access_expires_at,
                session_expires_at=self.session_expires_at,
                remember_me=False
            )
        )

        response = self.login()

        self.assert_login_error(
            response,
            500,
            "INTERNAL_SERVER_ERROR"
        )

    def test_invalid_refresh_token_result_rejected(self):

        self.services.sessions.login.side_effect = None

        self.services.sessions.login.return_value = (
            AuthSessionResult(
                user_id=self.user_id,
                session_id=self.session_id,
                access_token=self.access_token,
                refresh_token="invalid-refresh-token",
                access_expires_at=self.access_expires_at,
                session_expires_at=self.session_expires_at,
                remember_me=False
            )
        )

        response = self.login()

        self.assert_login_error(
            response,
            500,
            "INTERNAL_SERVER_ERROR"
        )


# ==========================================
# 14. EXECUTE TEST SUITE
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - LOGIN API TESTS")
    print("=" * 65)

    unittest.main(verbosity=2)