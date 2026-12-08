# DOCUFLOW AI - LOGOUT API TESTS

import secrets
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from unittest.mock import MagicMock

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

from .services.auth_browser_security import (
    REFRESH_COOKIE_NAME,
    REFRESH_COOKIE_PATH
)

from .services.access_token_service import (
    InvalidAccessToken
)


# ==========================================
# 1. TEST CONFIGURATION
# ==========================================

API_PREFIX = "/api/v1"

LOGOUT_URL = f"{API_PREFIX}/auth/logout"

LOGOUT_ALL_URL = f"{API_PREFIX}/auth/logout-all"

BASE_URL = "http://127.0.0.1:8000"

CURRENT_LOGOUT_MESSAGE = (
    "Logged out successfully."
)

ALL_LOGOUT_MESSAGE = (
    "Logged out from all devices successfully."
)


# ==========================================
# 2. LOGOUT API TEST SUITE
# ==========================================

class LogoutRouteTests(unittest.TestCase):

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

        self.addCleanup(
            self.app.dependency_overrides.clear
        )

        self.refresh_token = (
            secrets.token_hex(32)
        )

        self.access_token = (
            secrets.token_hex(32)
        )

        self.services.session_revocation.logout_current.return_value = (
            True
        )

        self.services.session_revocation.logout_all.return_value = (
            3
        )


    # ======================================
    # 3. REQUEST HELPERS
    # ======================================

    def logout(
        self,
        *,
        include_cookie=True,
        include_origin=True,
        token=None,
        extra_headers=None,
        **kwargs
    ):

        headers = {}

        if include_origin:

            headers["Origin"] = BASE_URL

        if include_cookie:

            supplied_token = (
                self.refresh_token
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
            LOGOUT_URL,
            headers=headers,
            **kwargs
        )


    def logout_all(
        self,
        *,
        include_access=True,
        include_cookie=True,
        include_origin=True,
        token=None,
        extra_headers=None,
        **kwargs
    ):

        headers = {}

        if include_origin:

            headers["Origin"] = BASE_URL

        if include_access:

            supplied_token = (
                self.access_token
                if token is None
                else token
            )

            headers["Authorization"] = (
                f"Bearer {supplied_token}"
            )

        if include_cookie:

            headers["Cookie"] = (
                f"{REFRESH_COOKIE_NAME}="
                f"{self.refresh_token}"
            )

        if extra_headers:

            headers.update(
                extra_headers
            )

        return self.client.post(
            LOGOUT_ALL_URL,
            headers=headers,
            **kwargs
        )


    # ======================================
    # 4. RESPONSE ASSERTION HELPERS
    # ======================================

    def assert_logout_success(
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
            {"message": expected_message}
        )

        self.assertEqual(
            response.headers["cache-control"],
            "no-store"
        )

        self.assertNotIn(
            self.refresh_token,
            response.text
        )

        self.assertNotIn(
            self.access_token,
            response.text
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
            cookie
            for cookie in cookies

            if cookie.startswith(
                f"{REFRESH_COOKIE_NAME}="
            )
        ]

        self.assertEqual(
            len(matching),
            1
        )

        cookie = matching[0].lower()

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

        self.assertNotIn(
            self.refresh_token,
            matching[0]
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

        self.assertNotIn(
            self.refresh_token,
            response.text
        )

        self.assertNotIn(
            self.access_token,
            response.text
        )

        self.assertNotIn(
            "set-cookie",
            response.headers
        )


    # ======================================
    # 5. CURRENT SESSION LOGOUT
    # ======================================

    def test_current_session_logout(self):

        response = self.logout()

        self.assert_logout_success(
            response,
            CURRENT_LOGOUT_MESSAGE
        )

        self.services.session_revocation.logout_current.assert_called_once_with(
            self.refresh_token
        )

        self.services.session_revocation.logout_all.assert_not_called()


    def test_current_logout_removes_cookie(self):

        response = self.logout()

        self.assert_logout_success(
            response,
            CURRENT_LOGOUT_MESSAGE
        )

        self.assert_cookie_removed(
            response
        )


    def test_current_logout_requires_no_access_token(self):

        response = self.logout()

        self.assert_logout_success(
            response,
            CURRENT_LOGOUT_MESSAGE
        )

        self.services.access_tokens.authenticate.assert_not_called()


    def test_current_logout_with_invalid_access_token(self):

        response = self.logout(
            extra_headers={
                "Authorization": (
                    "Bearer expired-token"
                )
            }
        )

        self.assert_logout_success(
            response,
            CURRENT_LOGOUT_MESSAGE
        )

        self.services.session_revocation.logout_current.assert_called_once_with(
            self.refresh_token
        )


    def test_current_logout_is_idempotent(self):

        self.services.session_revocation.logout_current.side_effect = [
            True,
            False
        ]

        first = self.logout()

        second = self.logout()

        self.assert_logout_success(
            first,
            CURRENT_LOGOUT_MESSAGE
        )

        self.assert_logout_success(
            second,
            CURRENT_LOGOUT_MESSAGE
        )

        self.assert_cookie_removed(first)

        self.assert_cookie_removed(second)

        self.assertEqual(
            self.services.session_revocation.logout_current.call_count,
            2
        )


    def test_unknown_refresh_token_returns_generic_success(self):

        self.services.session_revocation.logout_current.return_value = (
            False
        )

        response = self.logout()

        self.assert_logout_success(
            response,
            CURRENT_LOGOUT_MESSAGE
        )

        self.assert_cookie_removed(
            response
        )


    def test_missing_refresh_cookie(self):

        response = self.logout(
            include_cookie=False
        )

        self.assert_logout_success(
            response,
            CURRENT_LOGOUT_MESSAGE
        )

        self.assert_cookie_removed(
            response
        )

        self.services.session_revocation.logout_current.assert_not_called()


    def test_empty_refresh_cookie(self):

        response = self.logout(
            token=""
        )

        self.assert_logout_success(
            response,
            CURRENT_LOGOUT_MESSAGE
        )

        self.assert_cookie_removed(
            response
        )

        self.services.session_revocation.logout_current.assert_not_called()


    def test_malformed_refresh_cookie(self):

        response = self.logout(
            token="invalid-refresh-token"
        )

        self.assert_logout_success(
            response,
            CURRENT_LOGOUT_MESSAGE
        )

        self.assert_cookie_removed(
            response
        )

        self.services.session_revocation.logout_current.assert_not_called()


    def test_uppercase_refresh_cookie(self):

        response = self.logout(
            token="A" * 64
        )

        self.assert_logout_success(
            response,
            CURRENT_LOGOUT_MESSAGE
        )

        self.assert_cookie_removed(
            response
        )

        self.services.session_revocation.logout_current.assert_not_called()


    def test_duplicate_refresh_cookies(self):

        response = self.logout(
            extra_headers={
                "Cookie": (
                    f"{REFRESH_COOKIE_NAME}="
                    f"{self.refresh_token}; "
                    f"{REFRESH_COOKIE_NAME}="
                    f"{self.refresh_token}"
                )
            }
        )

        self.assert_logout_success(
            response,
            CURRENT_LOGOUT_MESSAGE
        )

        self.assert_cookie_removed(
            response
        )

        self.services.session_revocation.logout_current.assert_not_called()


    def test_bearer_cannot_replace_refresh_cookie(self):

        response = self.logout(
            include_cookie=False,
            extra_headers={
                "Authorization": (
                    f"Bearer {self.refresh_token}"
                )
            }
        )

        self.assert_logout_success(
            response,
            CURRENT_LOGOUT_MESSAGE
        )

        self.assert_cookie_removed(
            response
        )

        self.services.session_revocation.logout_current.assert_not_called()


    def test_json_cannot_replace_refresh_cookie(self):

        response = self.logout(
            include_cookie=False,
            json={
                "refresh_token": (
                    self.refresh_token
                )
            }
        )

        self.assert_logout_success(
            response,
            CURRENT_LOGOUT_MESSAGE
        )

        self.services.session_revocation.logout_current.assert_not_called()


    def test_query_cannot_replace_refresh_cookie(self):

        response = self.logout(
            include_cookie=False,
            params={
                "refresh_token": (
                    self.refresh_token
                )
            }
        )

        self.assert_logout_success(
            response,
            CURRENT_LOGOUT_MESSAGE
        )

        self.services.session_revocation.logout_current.assert_not_called()


    # ======================================
    # 6. CURRENT LOGOUT BROWSER SECURITY
    # ======================================

    def test_current_logout_missing_origin(self):

        response = self.logout(
            include_origin=False
        )

        self.assert_safe_error(
            response,
            403,
            "FORBIDDEN"
        )

        self.services.session_revocation.logout_current.assert_not_called()


    def test_current_logout_untrusted_origin(self):

        response = self.logout(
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

        self.services.session_revocation.logout_current.assert_not_called()


    def test_current_logout_cross_site_request(self):

        response = self.logout(
            extra_headers={
                "Sec-Fetch-Site": "cross-site"
            }
        )

        self.assert_safe_error(
            response,
            403,
            "FORBIDDEN"
        )

        self.services.session_revocation.logout_current.assert_not_called()


    def test_current_logout_trusted_frontend(self):

        response = self.logout(
            extra_headers={
                "Origin": (
                    "http://127.0.0.1:5173"
                )
            }
        )

        self.assert_logout_success(
            response,
            CURRENT_LOGOUT_MESSAGE
        )


    def test_current_logout_duplicate_origins(self):

        response = self.client.post(
            LOGOUT_URL,
            headers=[
                ("Origin", BASE_URL),
                ("Origin", BASE_URL),
                (
                    "Cookie",
                    f"{REFRESH_COOKIE_NAME}="
                    f"{self.refresh_token}"
                )
            ]
        )

        self.assert_safe_error(
            response,
            403,
            "FORBIDDEN"
        )

        self.services.session_revocation.logout_current.assert_not_called()


    def test_current_logout_https_secure_cookie_removal(self):

        with TestClient(
            self.app,
            base_url="https://localhost",
            client=("127.0.0.1", 12345),
            raise_server_exceptions=False
        ) as client:

            response = client.post(
                LOGOUT_URL,
                headers={
                    "Origin": "https://localhost",
                    "Cookie": (
                        f"{REFRESH_COOKIE_NAME}="
                        f"{self.refresh_token}"
                    )
                }
            )

        self.assert_logout_success(
            response,
            CURRENT_LOGOUT_MESSAGE
        )

        self.assert_cookie_removed(
            response,
            secure=True
        )


    # ======================================
    # 7. LOGOUT FROM ALL DEVICES
    # ======================================

    def test_logout_all_sessions(self):

        response = self.logout_all()

        self.assert_logout_success(
            response,
            ALL_LOGOUT_MESSAGE
        )

        self.services.session_revocation.logout_all.assert_called_once_with(
            self.access_token
        )

        self.services.session_revocation.logout_current.assert_not_called()


    def test_logout_all_removes_cookie(self):

        response = self.logout_all()

        self.assert_logout_success(
            response,
            ALL_LOGOUT_MESSAGE
        )

        self.assert_cookie_removed(
            response
        )


    def test_logout_all_without_refresh_cookie(self):

        response = self.logout_all(
            include_cookie=False
        )

        self.assert_logout_success(
            response,
            ALL_LOGOUT_MESSAGE
        )

        self.assert_cookie_removed(
            response
        )

        self.services.session_revocation.logout_all.assert_called_once_with(
            self.access_token
        )


    def test_logout_all_does_not_expose_session_count(self):

        self.services.session_revocation.logout_all.return_value = (
            25
        )

        response = self.logout_all()

        self.assert_logout_success(
            response,
            ALL_LOGOUT_MESSAGE
        )

        self.assertNotIn(
            "revoked_count",
            response.json()
        )

        self.assertNotIn(
            "session_ids",
            response.json()
        )


    def test_logout_all_ignores_supplied_user_identity(self):

        response = self.logout_all(
            json={
                "user_id": (
                    "00000000-0000-4000-8000-000000000001"
                ),
                "session_id": (
                    "00000000-0000-4000-8000-000000000002"
                )
            }
        )

        self.assert_logout_success(
            response,
            ALL_LOGOUT_MESSAGE
        )

        self.services.session_revocation.logout_all.assert_called_once_with(
            self.access_token
        )


    # ======================================
    # 8. LOGOUT ALL CREDENTIAL VALIDATION
    # ======================================

    def test_logout_all_missing_access_token(self):

        response = self.logout_all(
            include_access=False
        )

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

        self.services.session_revocation.logout_all.assert_not_called()


    def test_logout_all_malformed_access_token(self):

        response = self.logout_all(
            token="invalid-token"
        )

        self.assert_safe_error(
            response,
            401,
            "UNAUTHORIZED"
        )

        self.services.session_revocation.logout_all.assert_not_called()


    def test_logout_all_uppercase_access_token(self):

        response = self.logout_all(
            token="A" * 64
        )

        self.assert_safe_error(
            response,
            401,
            "UNAUTHORIZED"
        )

        self.services.session_revocation.logout_all.assert_not_called()


    def test_logout_all_wrong_authorization_scheme(self):

        response = self.logout_all(
            extra_headers={
                "Authorization": (
                    f"Basic {self.access_token}"
                )
            }
        )

        self.assert_safe_error(
            response,
            401,
            "UNAUTHORIZED"
        )

        self.services.session_revocation.logout_all.assert_not_called()


    def test_logout_all_duplicate_authorization_headers(self):

        response = self.client.post(
            LOGOUT_ALL_URL,
            headers=[
                ("Origin", BASE_URL),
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

        self.assert_safe_error(
            response,
            401,
            "UNAUTHORIZED"
        )

        self.services.session_revocation.logout_all.assert_not_called()


    def test_logout_all_invalid_or_expired_access_token(self):

        self.services.session_revocation.logout_all.side_effect = (
            InvalidAccessToken(
                "PRIVATE_INVALID_ACCESS_TOKEN"
            )
        )

        response = self.logout_all()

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


    def test_logout_all_cookie_cannot_replace_access_token(self):

        response = self.logout_all(
            include_access=False,
            include_cookie=True
        )

        self.assert_safe_error(
            response,
            401,
            "UNAUTHORIZED"
        )

        self.services.session_revocation.logout_all.assert_not_called()


    def test_logout_all_json_cannot_replace_access_token(self):

        response = self.logout_all(
            include_access=False,
            json={
                "access_token": (
                    self.access_token
                )
            }
        )

        self.assert_safe_error(
            response,
            401,
            "UNAUTHORIZED"
        )

        self.services.session_revocation.logout_all.assert_not_called()


    # ======================================
    # 9. LOGOUT ALL BROWSER SECURITY
    # ======================================

    def test_logout_all_missing_origin(self):

        response = self.logout_all(
            include_origin=False
        )

        self.assert_safe_error(
            response,
            403,
            "FORBIDDEN"
        )

        self.services.session_revocation.logout_all.assert_not_called()


    def test_logout_all_untrusted_origin(self):

        response = self.logout_all(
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

        self.services.session_revocation.logout_all.assert_not_called()


    def test_logout_all_cross_site_request(self):

        response = self.logout_all(
            extra_headers={
                "Sec-Fetch-Site": "cross-site"
            }
        )

        self.assert_safe_error(
            response,
            403,
            "FORBIDDEN"
        )

        self.services.session_revocation.logout_all.assert_not_called()


    def test_logout_all_trusted_frontend(self):

        response = self.logout_all(
            extra_headers={
                "Origin": (
                    "http://127.0.0.1:5173"
                )
            }
        )

        self.assert_logout_success(
            response,
            ALL_LOGOUT_MESSAGE
        )


    def test_logout_all_https_secure_cookie_removal(self):

        with TestClient(
            self.app,
            base_url="https://localhost",
            client=("127.0.0.1", 12345),
            raise_server_exceptions=False
        ) as client:

            response = client.post(
                LOGOUT_ALL_URL,
                headers={
                    "Origin": "https://localhost",
                    "Authorization": (
                        f"Bearer {self.access_token}"
                    )
                }
            )

        self.assert_logout_success(
            response,
            ALL_LOGOUT_MESSAGE
        )

        self.assert_cookie_removed(
            response,
            secure=True
        )


    # ======================================
    # 10. DATABASE FAILURE HANDLING
    # ======================================

    def test_current_logout_database_failure(self):

        self.services.session_revocation.logout_current.side_effect = (
            OperationalError(
                None,
                None,
                Exception(
                    "PRIVATE_DATABASE_INFORMATION"
                )
            )
        )

        response = self.logout()

        self.assert_safe_error(
            response,
            503,
            "DATABASE_UNAVAILABLE"
        )


    def test_current_logout_database_timeout(self):

        self.services.session_revocation.logout_current.side_effect = (
            DatabaseTimeoutError(
                "PRIVATE_DATABASE_TIMEOUT"
            )
        )

        response = self.logout()

        self.assert_safe_error(
            response,
            503,
            "DATABASE_UNAVAILABLE"
        )


    def test_current_logout_unexpected_failure(self):

        self.services.session_revocation.logout_current.side_effect = (
            RuntimeError(
                "PRIVATE_REVOCATION_FAILURE"
            )
        )

        response = self.logout()

        self.assert_safe_error(
            response,
            500,
            "INTERNAL_SERVER_ERROR"
        )


    def test_logout_all_database_failure(self):

        self.services.session_revocation.logout_all.side_effect = (
            OperationalError(
                None,
                None,
                Exception(
                    "PRIVATE_DATABASE_INFORMATION"
                )
            )
        )

        response = self.logout_all()

        self.assert_safe_error(
            response,
            503,
            "DATABASE_UNAVAILABLE"
        )


    def test_logout_all_database_timeout(self):

        self.services.session_revocation.logout_all.side_effect = (
            DatabaseTimeoutError(
                "PRIVATE_DATABASE_TIMEOUT"
            )
        )

        response = self.logout_all()

        self.assert_safe_error(
            response,
            503,
            "DATABASE_UNAVAILABLE"
        )


    def test_logout_all_unexpected_failure(self):

        self.services.session_revocation.logout_all.side_effect = (
            RuntimeError(
                "PRIVATE_REVOCATION_FAILURE"
            )
        )

        response = self.logout_all()

        self.assert_safe_error(
            response,
            500,
            "INTERNAL_SERVER_ERROR"
        )


    # ======================================
    # 11. HTTP METHOD AND OPENAPI CONTRACT
    # ======================================

    def test_current_logout_get_not_allowed(self):

        response = self.client.get(
            LOGOUT_URL
        )

        self.assert_safe_error(
            response,
            405,
            "METHOD_NOT_ALLOWED"
        )

        self.services.session_revocation.logout_current.assert_not_called()


    def test_logout_all_get_not_allowed(self):

        response = self.client.get(
            LOGOUT_ALL_URL
        )

        self.assert_safe_error(
            response,
            405,
            "METHOD_NOT_ALLOWED"
        )

        self.services.session_revocation.logout_all.assert_not_called()


    def test_openapi_logout_routes_registered(self):

        response = self.client.get(
            "/openapi.json"
        )

        self.assertEqual(
            response.status_code,
            200
        )

        paths = response.json()["paths"]

        for path in (
            LOGOUT_URL,
            LOGOUT_ALL_URL
        ):

            self.assertIn(
                path,
                paths
            )

            self.assertIn(
                "post",
                paths[path]
            )


    def test_logout_routes_require_no_json_body(self):

        response = self.client.get(
            "/openapi.json"
        )

        self.assertEqual(
            response.status_code,
            200
        )

        paths = response.json()["paths"]

        for path in (
            LOGOUT_URL,
            LOGOUT_ALL_URL
        ):

            self.assertNotIn(
                "requestBody",
                paths[path]["post"]
            )


    def test_logout_response_schema(self):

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
            ["AuthMessageResponse"]
        )

        self.assertEqual(
            set(schema["properties"]),
            {"message"}
        )


# ==========================================
# 12. EXECUTE AUTOMATED TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)

    print(
        "DOCUFLOW AI - LOGOUT API TESTS"
    )

    print("=" * 65)

    unittest.main(
        verbosity=2
    )