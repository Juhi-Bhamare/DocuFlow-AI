# DOCUFLOW AI - REFRESH AUTHENTICATION API TESTS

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
from .auth_dependencies import get_auth_services

from .services.api_config import APISettings

from .services.api_errors import (
    register_exception_handlers
)

from .services.auth_browser_security import (
    REFRESH_COOKIE_NAME,
    REFRESH_COOKIE_PATH
)

from .services.refresh_token_service import (
    InvalidRefreshToken,
    RefreshTokenReplayDetected
)


# ==========================================
# 1. TEST CONSTANTS
# ==========================================

API_PREFIX = "/api/v1"

REFRESH_URL = f"{API_PREFIX}/auth/refresh"

BASE_URL = "http://127.0.0.1:8000"

EXPECTED_RESPONSE_FIELDS = {
    "user_id",
    "session_id",
    "access_token",
    "token_type",
    "access_expires_at",
    "session_expires_at",
    "remember_me"
}


# ==========================================
# 2. REFRESH ROUTE TEST SUITE
# ==========================================

class RefreshRouteTests(unittest.TestCase):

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
            client=("127.0.0.1", 12345),
            raise_server_exceptions=False
        )

        self.addCleanup(
            self.client.close
        )

        self.user_id = uuid4()

        self.session_id = uuid4()

        self.old_refresh_token = (
            secrets.token_hex(32)
        )

        self.new_access_token = (
            secrets.token_hex(32)
        )

        self.new_refresh_token = (
            secrets.token_hex(32)
        )

        self.now = datetime.now(
            timezone.utc
        )

        self.result = SimpleNamespace(
            user_id=self.user_id,
            session_id=self.session_id,
            access_token=self.new_access_token,
            refresh_token=self.new_refresh_token,
            access_expires_at=(
                self.now + timedelta(minutes=15)
            ),
            session_expires_at=(
                self.now + timedelta(hours=23)
            ),
            remember_me=False
        )

        self.services.refresh_tokens.rotate.return_value = (
            self.result
        )

        self.addCleanup(
            self.app.dependency_overrides.clear
        )


    # ======================================
    # 3. REQUEST HELPERS
    # ======================================

    def refresh(
        self,
        *,
        include_cookie=True,
        token=None,
        extra_headers=None,
        include_origin=True,
        **kwargs
    ):

        headers = {}

        if include_origin:

            headers["Origin"] = BASE_URL

        if include_cookie:

            supplied_token = (
                self.old_refresh_token
                if token is None
                else token
            )

            headers["Cookie"] = (
                f"{REFRESH_COOKIE_NAME}="
                f"{supplied_token}"
            )

        if extra_headers:

            headers.update(
                extra_headers
            )

        return self.client.post(
            REFRESH_URL,
            headers=headers,
            **kwargs
        )


    def assert_safe_error(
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
            set(data),
            {"error"}
        )

        self.assertEqual(
            set(data["error"]),
            {"code", "message"}
        )

        self.assertEqual(
            data["error"]["code"],
            expected_code
        )

        self.assertTrue(
            data["error"]["message"]
        )

        self.assertEqual(
            response.headers["cache-control"],
            "no-store"
        )

        self.assertNotIn(
            "PRIVATE_",
            response.text
        )

        for credential in (
            self.old_refresh_token,
            self.new_access_token,
            self.new_refresh_token
        ):

            self.assertNotIn(
                credential,
                response.text
            )


    # ======================================
    # 4. SUCCESSFUL REFRESH
    # ======================================

    def test_successful_refresh(self):

        response = self.refresh()

        self.assertEqual(
            response.status_code,
            200,
            response.text
        )

        self.services.refresh_tokens.rotate.assert_called_once_with(
            self.old_refresh_token
        )


    def test_refresh_response_fields(self):

        response = self.refresh()

        self.assertEqual(
            response.status_code,
            200
        )

        data = response.json()

        self.assertEqual(
            set(data),
            EXPECTED_RESPONSE_FIELDS
        )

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
            self.new_access_token
        )

        self.assertEqual(
            data["token_type"],
            "bearer"
        )

        self.assertIs(
            data["remember_me"],
            False
        )


    def test_session_identity_preserved(self):

        response = self.refresh()

        self.assertEqual(
            response.status_code,
            200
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


    def test_session_expiration_preserved(self):

        response = self.refresh()

        self.assertEqual(
            response.status_code,
            200
        )

        data = response.json()

        actual_expiration = datetime.fromisoformat(
            data["session_expires_at"]
            .replace("Z", "+00:00")
        )

        self.assertEqual(
            actual_expiration,
            self.result.session_expires_at
        )


    def test_access_expiration_preserved(self):

        response = self.refresh()

        self.assertEqual(
            response.status_code,
            200
        )

        actual_expiration = datetime.fromisoformat(
            response.json()["access_expires_at"]
            .replace("Z", "+00:00")
        )

        self.assertEqual(
            actual_expiration,
            self.result.access_expires_at
        )


    def test_refresh_does_not_require_access_token(self):

        response = self.refresh()

        self.assertEqual(
            response.status_code,
            200
        )

        self.services.access_tokens.authenticate.assert_not_called()


    def test_expired_access_token_does_not_block_refresh(self):

        response = self.refresh(
            extra_headers={
                "Authorization": "Bearer expired-token"
            }
        )

        self.assertEqual(
            response.status_code,
            200
        )

        self.services.access_tokens.authenticate.assert_not_called()


    # ======================================
    # 5. RESPONSE CREDENTIAL PROTECTION
    # ======================================

    def test_refresh_token_not_exposed_in_json(self):

        response = self.refresh()

        self.assertEqual(
            response.status_code,
            200
        )

        self.assertNotIn(
            "refresh_token",
            response.json()
        )

        self.assertNotIn(
            self.new_refresh_token,
            response.text
        )


    def test_old_refresh_token_not_exposed(self):

        response = self.refresh()

        self.assertEqual(
            response.status_code,
            200
        )

        self.assertNotIn(
            self.old_refresh_token,
            response.text
        )

        self.assertNotIn(
            self.old_refresh_token,
            response.headers["set-cookie"]
        )


    def test_no_sensitive_internal_fields(self):

        response = self.refresh()

        self.assertEqual(
            response.status_code,
            200
        )

        data = response.json()

        for field in (
            "password",
            "password_hash",
            "refresh_token",
            "token_hash",
            "access_token_hash",
            "otp",
            "otp_secret_key"
        ):

            self.assertNotIn(
                field,
                data
            )


    def test_successful_response_not_cached(self):

        response = self.refresh()

        self.assertEqual(
            response.status_code,
            200
        )

        self.assertEqual(
            response.headers["cache-control"],
            "no-store"
        )


    # ======================================
    # 6. REFRESH COOKIE REPLACEMENT
    # ======================================

    def test_replacement_cookie_issued(self):

        response = self.refresh()

        self.assertEqual(
            response.status_code,
            200
        )

        cookie = response.headers[
            "set-cookie"
        ]

        self.assertIn(
            f"{REFRESH_COOKIE_NAME}="
            f"{self.new_refresh_token}",
            cookie
        )


    def test_replacement_cookie_security_attributes(self):

        response = self.refresh()

        self.assertEqual(
            response.status_code,
            200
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


    def test_standard_session_cookie_remains_nonpersistent(self):

        self.result.remember_me = False

        response = self.refresh()

        self.assertEqual(
            response.status_code,
            200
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


    def test_remember_me_preserved(self):

        self.result.remember_me = True

        self.result.session_expires_at = (
            self.now + timedelta(days=3)
        )

        response = self.refresh()

        self.assertEqual(
            response.status_code,
            200
        )

        self.assertIs(
            response.json()["remember_me"],
            True
        )

        self.assertIn(
            "max-age=",
            response.headers[
                "set-cookie"
            ].lower()
        )


    def test_remember_me_cookie_age_bounded(self):

        self.result.remember_me = True

        self.result.session_expires_at = (
            self.now + timedelta(days=3)
        )

        response = self.refresh()

        self.assertEqual(
            response.status_code,
            200
        )

        cookie = response.headers[
            "set-cookie"
        ]

        match = re.search(
            r"Max-Age=(\d+)",
            cookie,
            re.IGNORECASE
        )

        self.assertIsNotNone(
            match
        )

        max_age = int(
            match.group(1)
        )

        self.assertGreater(
            max_age,
            0
        )

        self.assertLessEqual(
            max_age,
            259200
        )


    def test_local_http_cookie_allowed(self):

        response = self.refresh()

        self.assertEqual(
            response.status_code,
            200
        )

        self.assertNotIn(
            "; secure",
            response.headers[
                "set-cookie"
            ].lower()
        )


    def test_https_cookie_is_secure(self):

        with TestClient(
            self.app,
            base_url="https://localhost",
            client=("127.0.0.1", 12345),
            raise_server_exceptions=False
        ) as client:

            response = client.post(
                REFRESH_URL,
                headers={
                    "Origin": "https://localhost",
                    "Cookie": (
                        f"{REFRESH_COOKIE_NAME}="
                        f"{self.old_refresh_token}"
                    )
                }
            )

        self.assertEqual(
            response.status_code,
            200
        )

        self.assertIn(
            "; secure",
            response.headers[
                "set-cookie"
            ].lower()
        )


    # ======================================
    # 7. INVALID COOKIE PROTECTION
    # ======================================

    def test_missing_refresh_cookie(self):

        response = self.refresh(
            include_cookie=False
        )

        self.assert_safe_error(
            response,
            401,
            "UNAUTHORIZED"
        )

        self.services.refresh_tokens.rotate.assert_not_called()


    def test_empty_refresh_cookie(self):

        response = self.refresh(
            token=""
        )

        self.assert_safe_error(
            response,
            401,
            "UNAUTHORIZED"
        )

        self.services.refresh_tokens.rotate.assert_not_called()


    def test_malformed_refresh_cookie(self):

        response = self.refresh(
            token="invalid-refresh-token"
        )

        self.assert_safe_error(
            response,
            401,
            "UNAUTHORIZED"
        )

        self.services.refresh_tokens.rotate.assert_not_called()


    def test_uppercase_refresh_cookie_rejected(self):

        response = self.refresh(
            token="A" * 64
        )

        self.assert_safe_error(
            response,
            401,
            "UNAUTHORIZED"
        )

        self.services.refresh_tokens.rotate.assert_not_called()


    def test_invalid_token_lengths(self):

        for token in (
            "a" * 63,
            "a" * 65
        ):

            with self.subTest(
                length=len(token)
            ):

                response = self.refresh(
                    token=token
                )

                self.assert_safe_error(
                    response,
                    401,
                    "UNAUTHORIZED"
                )

        self.services.refresh_tokens.rotate.assert_not_called()


    def test_duplicate_refresh_cookies_rejected(self):

        response = self.refresh(
            extra_headers={
                "Cookie": (
                    f"{REFRESH_COOKIE_NAME}="
                    f"{self.old_refresh_token}; "
                    f"{REFRESH_COOKIE_NAME}="
                    f"{self.old_refresh_token}"
                )
            }
        )

        self.assert_safe_error(
            response,
            401,
            "UNAUTHORIZED"
        )

        self.services.refresh_tokens.rotate.assert_not_called()


    def test_bearer_token_cannot_replace_cookie(self):

        response = self.refresh(
            include_cookie=False,
            extra_headers={
                "Authorization": (
                    "Bearer "
                    f"{self.old_refresh_token}"
                )
            }
        )

        self.assert_safe_error(
            response,
            401,
            "UNAUTHORIZED"
        )

        self.services.refresh_tokens.rotate.assert_not_called()


    def test_json_token_cannot_replace_cookie(self):

        response = self.refresh(
            include_cookie=False,
            json={
                "refresh_token": (
                    self.old_refresh_token
                )
            }
        )

        self.assert_safe_error(
            response,
            401,
            "UNAUTHORIZED"
        )

        self.services.refresh_tokens.rotate.assert_not_called()


    def test_query_token_cannot_replace_cookie(self):

        response = self.refresh(
            include_cookie=False,
            params={
                "refresh_token": (
                    self.old_refresh_token
                )
            }
        )

        self.assert_safe_error(
            response,
            401,
            "UNAUTHORIZED"
        )

        self.services.refresh_tokens.rotate.assert_not_called()


    # ======================================
    # 8. BROWSER SECURITY
    # ======================================

    def test_missing_origin_rejected(self):

        response = self.refresh(
            include_origin=False
        )

        self.assert_safe_error(
            response,
            403,
            "FORBIDDEN"
        )

        self.services.refresh_tokens.rotate.assert_not_called()


    def test_untrusted_origin_rejected(self):

        response = self.refresh(
            extra_headers={
                "Origin": (
                    "https://untrusted.example"
                )
            }
        )

        self.assert_safe_error(
            response,
            403,
            "FORBIDDEN"
        )

        self.services.refresh_tokens.rotate.assert_not_called()


    def test_cross_site_request_rejected(self):

        response = self.refresh(
            extra_headers={
                "Sec-Fetch-Site": "cross-site"
            }
        )

        self.assert_safe_error(
            response,
            403,
            "FORBIDDEN"
        )

        self.services.refresh_tokens.rotate.assert_not_called()


    def test_null_origin_rejected(self):

        response = self.refresh(
            extra_headers={
                "Origin": "null"
            }
        )

        self.assert_safe_error(
            response,
            403,
            "FORBIDDEN"
        )

        self.services.refresh_tokens.rotate.assert_not_called()


    def test_trusted_local_frontend_origin(self):

        response = self.refresh(
            extra_headers={
                "Origin": (
                    "http://127.0.0.1:5173"
                )
            }
        )

        self.assertEqual(
            response.status_code,
            200
        )


    def test_duplicate_origin_headers_rejected(self):

        response = self.client.post(
            REFRESH_URL,
            headers=[
                ("Origin", BASE_URL),
                ("Origin", BASE_URL),
                (
                    "Cookie",
                    f"{REFRESH_COOKIE_NAME}="
                    f"{self.old_refresh_token}"
                )
            ]
        )

        self.assert_safe_error(
            response,
            403,
            "FORBIDDEN"
        )

        self.services.refresh_tokens.rotate.assert_not_called()


    def test_security_validation_precedes_rotation(self):

        response = self.refresh(
            include_cookie=False,
            extra_headers={
                "Origin": (
                    "https://untrusted.example"
                )
            }
        )

        self.assert_safe_error(
            response,
            403,
            "FORBIDDEN"
        )

        self.services.refresh_tokens.rotate.assert_not_called()


    # ======================================
    # 9. INVALID SESSION AND REPLAY
    # ======================================

    def test_invalid_refresh_token(self):

        self.services.refresh_tokens.rotate.side_effect = (
            InvalidRefreshToken(
                "PRIVATE_INVALID_CREDENTIAL"
            )
        )

        response = self.refresh()

        self.assert_safe_error(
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


    def test_replayed_refresh_token(self):

        self.services.refresh_tokens.rotate.side_effect = (
            RefreshTokenReplayDetected(
                "PRIVATE_REPLAY_DETECTED"
            )
        )

        response = self.refresh()

        self.assert_safe_error(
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


    def test_replay_and_invalid_token_responses_identical(self):

        self.services.refresh_tokens.rotate.side_effect = (
            InvalidRefreshToken(
                "PRIVATE_INVALID_TOKEN"
            )
        )

        ordinary_response = self.refresh()

        self.services.refresh_tokens.rotate.side_effect = (
            RefreshTokenReplayDetected(
                "PRIVATE_REPLAY_DETECTED"
            )
        )

        replay_response = self.refresh()

        self.assertEqual(
            ordinary_response.status_code,
            401
        )

        self.assertEqual(
            replay_response.status_code,
            401
        )

        self.assertEqual(
            ordinary_response.json(),
            replay_response.json()
        )


    def test_failed_rotation_does_not_issue_cookie(self):

        self.services.refresh_tokens.rotate.side_effect = (
            InvalidRefreshToken(
                "PRIVATE_EXPIRED_CREDENTIAL"
            )
        )

        response = self.refresh()

        self.assert_safe_error(
            response,
            401,
            "UNAUTHORIZED"
        )

        self.assertNotIn(
            "set-cookie",
            response.headers
        )


    # ======================================
    # 10. DATABASE AND INTERNAL FAILURES
    # ======================================

    def test_database_operational_error(self):

        self.services.refresh_tokens.rotate.side_effect = (
            OperationalError(
                None,
                None,
                Exception(
                    "PRIVATE_DATABASE_INFORMATION"
                )
            )
        )

        response = self.refresh()

        self.assert_safe_error(
            response,
            503,
            "DATABASE_UNAVAILABLE"
        )

        self.assertNotIn(
            "set-cookie",
            response.headers
        )


    def test_database_timeout(self):

        self.services.refresh_tokens.rotate.side_effect = (
            DatabaseTimeoutError(
                "PRIVATE_DATABASE_TIMEOUT"
            )
        )

        response = self.refresh()

        self.assert_safe_error(
            response,
            503,
            "DATABASE_UNAVAILABLE"
        )


    def test_unexpected_service_failure(self):

        self.services.refresh_tokens.rotate.side_effect = (
            RuntimeError(
                "PRIVATE_INTERNAL_ERROR"
            )
        )

        response = self.refresh()

        self.assert_safe_error(
            response,
            500,
            "INTERNAL_SERVER_ERROR"
        )

        self.assertNotIn(
            "set-cookie",
            response.headers
        )


    def test_invalid_access_token_service_result(self):

        self.result.access_token = (
            "invalid-access-token"
        )

        response = self.refresh()

        self.assert_safe_error(
            response,
            500,
            "INTERNAL_SERVER_ERROR"
        )

        self.assertNotIn(
            "set-cookie",
            response.headers
        )


    def test_invalid_refresh_token_service_result(self):

        self.result.refresh_token = (
            "invalid-refresh-token"
        )

        response = self.refresh()

        self.assert_safe_error(
            response,
            500,
            "INTERNAL_SERVER_ERROR"
        )

        self.assertNotIn(
            "set-cookie",
            response.headers
        )


    # ======================================
    # 11. HTTP METHOD AND API CONTRACT
    # ======================================

    def test_get_request_not_allowed(self):

        response = self.client.get(
            REFRESH_URL
        )

        self.assert_safe_error(
            response,
            405,
            "METHOD_NOT_ALLOWED"
        )

        self.services.refresh_tokens.rotate.assert_not_called()


    def test_openapi_refresh_route_exists(self):

        response = self.client.get(
            "/openapi.json"
        )

        self.assertEqual(
            response.status_code,
            200
        )

        paths = response.json()["paths"]

        self.assertIn(
            REFRESH_URL,
            paths
        )

        self.assertIn(
            "post",
            paths[REFRESH_URL]
        )


    def test_openapi_refresh_requires_no_json_body(self):

        response = self.client.get(
            "/openapi.json"
        )

        self.assertEqual(
            response.status_code,
            200
        )

        operation = (
            response.json()["paths"]
            [REFRESH_URL]["post"]
        )

        self.assertNotIn(
            "requestBody",
            operation
        )


    def test_openapi_refresh_response_schema(self):

        response = self.client.get(
            "/openapi.json"
        )

        self.assertEqual(
            response.status_code,
            200
        )

        document = response.json()

        schema = (
            document["components"]["schemas"]
            ["AuthSessionResponse"]
        )

        self.assertEqual(
            set(schema["properties"]),
            EXPECTED_RESPONSE_FIELDS
        )

        self.assertNotIn(
            "refresh_token",
            schema["properties"]
        )


# ==========================================
# 12. EXECUTE AUTOMATED TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)

    print(
        "DOCUFLOW AI - REFRESH AUTHENTICATION API TESTS"
    )

    print("=" * 65)

    unittest.main(
        verbosity=2
    )