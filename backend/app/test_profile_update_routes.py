# DOCUFLOW AI - PROFILE UPDATE API TESTS

import secrets
import unittest

from datetime import datetime, timezone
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

from .services.access_token_service import (
    InvalidAccessToken
)

from .services.pending_registration_service import (
    RegistrationValidationError,
    MAX_RAW_NAME_LENGTH
)

from .services.auth_browser_security import (
    REFRESH_COOKIE_NAME,
    REFRESH_COOKIE_PATH
)


# ==========================================
# 1. TEST CONFIGURATION
# ==========================================

API_PREFIX = "/api/v1"
BASE_URL = "http://127.0.0.1:8000"
PROFILE_URL = f"{API_PREFIX}/auth/me"
CLIENT_IP = "127.0.0.1"


# ==========================================
# 2. PROFILE UPDATE API TESTS
# ==========================================

class ProfileUpdateRouteTests(unittest.TestCase):

    def setUp(self):

        self.app = FastAPI(debug=False)

        self.app.state.settings = APISettings(
            app_env="test"
        )

        register_exception_handlers(self.app)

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

        self.addCleanup(self.client.close)

        self.addCleanup(
            self.app.dependency_overrides.clear
        )

        self.user_id = uuid4()

        self.access_token = secrets.token_hex(32)

        self.refresh_token = secrets.token_hex(32)

        self.original_name = "Synthetic Test User"

        self.updated_name = "Updated Test User"

        self.now = datetime.now(timezone.utc)

        self.result = SimpleNamespace(
            user_id=self.user_id,
            full_name=self.updated_name,
            email="customer@example.com",
            phone_number="+918123456789",
            email_verified=True,
            phone_verified=True,
            is_active=True,
            created_at=self.now,
            updated_at=self.now
        )

        self.update_service = (
            self.services.user_profiles.update_profile
        )

        self.update_service.return_value = self.result


    # ======================================
    # 3. REQUEST HELPERS
    # ======================================

    def update_profile(
        self,
        payload=None,
        *,
        include_origin=True,
        include_access=True,
        access_token=None,
        extra_headers=None
    ):

        if payload is None:

            payload = {
                "full_name": self.updated_name
            }

        headers = {}

        if include_origin:

            headers["Origin"] = BASE_URL

        if include_access:

            token = (
                self.access_token
                if access_token is None
                else access_token
            )

            headers["Authorization"] = (
                f"Bearer {token}"
            )

        if extra_headers:

            headers.update(extra_headers)

        return self.client.patch(
            PROFILE_URL,
            json=payload,
            headers=headers
        )


    # ======================================
    # 4. RESPONSE ASSERTION HELPERS
    # ======================================

    def assert_no_store(self, response):

        self.assertEqual(
            response.headers.get("cache-control"),
            "no-store"
        )


    def assert_no_credentials(self, response):

        private_values = (
            self.access_token,
            self.refresh_token,
            "PRIVATE_INTERNAL_FAILURE",
            "PRIVATE_PASSWORD_HASH"
        )

        for value in private_values:

            self.assertNotIn(
                value,
                response.text
            )


    def assert_success(self, response):

        self.assertEqual(
            response.status_code,
            200,
            response.text
        )

        self.assert_no_store(response)

        self.assert_no_credentials(response)

        self.assertNotIn(
            "set-cookie",
            response.headers
        )

        return response.json()


    def assert_error(
        self,
        response,
        status_code,
        error_code
    ):

        self.assertEqual(
            response.status_code,
            status_code,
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
            error_code
        )

        self.assertTrue(
            data["error"]["message"]
        )

        self.assert_no_store(response)

        self.assert_no_credentials(response)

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


    def assert_validation_error(self, response):

        self.assert_error(
            response,
            422,
            "VALIDATION_ERROR"
        )


    def assert_forbidden(self, response):

        self.assert_error(
            response,
            403,
            "FORBIDDEN"
        )


    # ======================================
    # 5. SUCCESSFUL PROFILE UPDATES
    # ======================================

    def test_successful_profile_update(self):

        response = self.update_profile()

        data = self.assert_success(response)

        self.assertEqual(
            data["full_name"],
            self.updated_name
        )

        self.assertEqual(
            data["user_id"],
            str(self.user_id)
        )

        self.update_service.assert_called_once_with(
            access_token=self.access_token,
            full_name=self.updated_name
        )


    def test_exact_response_fields(self):

        data = self.assert_success(
            self.update_profile()
        )

        self.assertEqual(
            set(data),
            {
                "user_id",
                "full_name",
                "email",
                "phone_number",
                "email_verified",
                "phone_verified",
                "is_active",
                "created_at",
                "updated_at"
            }
        )


    def test_contact_information_preserved(self):

        data = self.assert_success(
            self.update_profile()
        )

        self.assertEqual(
            data["email"],
            self.result.email
        )

        self.assertEqual(
            data["phone_number"],
            self.result.phone_number
        )


    def test_account_verification_preserved(self):

        data = self.assert_success(
            self.update_profile()
        )

        self.assertTrue(
            data["email_verified"]
        )

        self.assertTrue(
            data["phone_verified"]
        )

        self.assertTrue(
            data["is_active"]
        )


    def test_profile_timestamps_serialized(self):

        data = self.assert_success(
            self.update_profile()
        )

        for key in (
            "created_at",
            "updated_at"
        ):

            parsed = datetime.fromisoformat(
                data[key].replace(
                    "Z",
                    "+00:00"
                )
            )

            self.assertEqual(
                parsed,
                self.now
            )


    def test_raw_name_passed_to_service(self):

        raw_name = "  Updated   Test User  "

        response = self.update_profile(
            payload={
                "full_name": raw_name
            }
        )

        data = self.assert_success(response)

        self.assertEqual(
            data["full_name"],
            self.updated_name
        )

        self.update_service.assert_called_once_with(
            access_token=self.access_token,
            full_name=raw_name
        )


    def test_unicode_name_update(self):

        name = "José García"

        self.result.full_name = name

        response = self.update_profile(
            payload={
                "full_name": name
            }
        )

        data = self.assert_success(response)

        self.assertEqual(
            data["full_name"],
            name
        )

        self.update_service.assert_called_once_with(
            access_token=self.access_token,
            full_name=name
        )


    def test_unchanged_name_response(self):

        self.result.full_name = (
            self.original_name
        )

        response = self.update_profile(
            payload={
                "full_name": self.original_name
            }
        )

        data = self.assert_success(response)

        self.assertEqual(
            data["full_name"],
            self.original_name
        )


    def test_internal_result_fields_not_exposed(self):

        self.result.password_hash = (
            "PRIVATE_PASSWORD_HASH"
        )

        self.result.access_token = (
            self.access_token
        )

        self.result.refresh_token = (
            self.refresh_token
        )

        data = self.assert_success(
            self.update_profile()
        )

        for field in (
            "password_hash",
            "access_token",
            "refresh_token"
        ):

            self.assertNotIn(
                field,
                data
            )


    # ======================================
    # 6. REQUEST SCHEMA VALIDATION
    # ======================================

    def test_missing_full_name_rejected(self):

        response = self.update_profile(
            payload={}
        )

        self.assert_validation_error(response)

        self.update_service.assert_not_called()


    def test_empty_full_name_rejected(self):

        response = self.update_profile(
            payload={
                "full_name": ""
            }
        )

        self.assert_validation_error(response)

        self.update_service.assert_not_called()


    def test_null_full_name_rejected(self):

        response = self.update_profile(
            payload={
                "full_name": None
            }
        )

        self.assert_validation_error(response)

        self.update_service.assert_not_called()


    def test_non_string_full_name_rejected(self):

        invalid_values = (
            12345,
            True,
            [],
            {},
            12.5
        )

        for value in invalid_values:

            with self.subTest(
                value_type=type(value).__name__
            ):

                response = self.update_profile(
                    payload={
                        "full_name": value
                    }
                )

                self.assert_validation_error(
                    response
                )

        self.update_service.assert_not_called()


    def test_oversized_name_rejected(self):

        response = self.update_profile(
            payload={
                "full_name": (
                    "a" * (
                        MAX_RAW_NAME_LENGTH + 1
                    )
                )
            }
        )

        self.assert_validation_error(response)

        self.update_service.assert_not_called()


    def test_service_name_validation_error(self):

        self.update_service.side_effect = (
            RegistrationValidationError(
                "PRIVATE_INTERNAL_FAILURE"
            )
        )

        response = self.update_profile(
            payload={
                "full_name": "   "
            }
        )

        self.assert_validation_error(response)

        self.update_service.assert_called_once_with(
            access_token=self.access_token,
            full_name="   "
        )


    # ======================================
    # 7. PROTECTED ACCOUNT FIELDS
    # ======================================

    def test_account_identity_modification_rejected(self):

        for field in (
            "user_id",
            "id",
            "account_id",
            "session_id"
        ):

            with self.subTest(field=field):

                response = self.update_profile(
                    payload={
                        "full_name": self.updated_name,
                        field: str(uuid4())
                    }
                )

                self.assert_validation_error(
                    response
                )

        self.update_service.assert_not_called()


    def test_contact_modification_rejected(self):

        protected_fields = {
            "email": "replacement@example.com",
            "phone_number": "+918765432109"
        }

        for field, value in protected_fields.items():

            with self.subTest(field=field):

                response = self.update_profile(
                    payload={
                        "full_name": self.updated_name,
                        field: value
                    }
                )

                self.assert_validation_error(
                    response
                )

        self.update_service.assert_not_called()


    def test_account_status_modification_rejected(self):

        protected_fields = {
            "is_active": False,
            "email_verified": True,
            "phone_verified": True,
            "is_admin": True,
            "role": "admin"
        }

        for field, value in protected_fields.items():

            with self.subTest(field=field):

                response = self.update_profile(
                    payload={
                        "full_name": self.updated_name,
                        field: value
                    }
                )

                self.assert_validation_error(
                    response
                )

        self.update_service.assert_not_called()


    def test_credential_modification_rejected(self):

        protected_fields = (
            "password",
            "password_hash",
            "current_password",
            "new_password",
            "access_token",
            "refresh_token",
            "otp_code"
        )

        for field in protected_fields:

            with self.subTest(field=field):

                response = self.update_profile(
                    payload={
                        "full_name": self.updated_name,
                        field: "PRIVATE_VALUE"
                    }
                )

                self.assert_validation_error(
                    response
                )

        self.update_service.assert_not_called()


    def test_timestamp_modification_rejected(self):

        for field in (
            "created_at",
            "updated_at",
            "email_verified_at",
            "phone_verified_at"
        ):

            with self.subTest(field=field):

                response = self.update_profile(
                    payload={
                        "full_name": self.updated_name,
                        field: self.now.isoformat()
                    }
                )

                self.assert_validation_error(
                    response
                )

        self.update_service.assert_not_called()


    def test_unknown_fields_rejected(self):

        response = self.update_profile(
            payload={
                "full_name": self.updated_name,
                "unexpected_field": "unexpected"
            }
        )

        self.assert_validation_error(response)

        self.update_service.assert_not_called()


    # ======================================
    # 8. AUTHENTICATION PROTECTION
    # ======================================

    def test_missing_access_token_rejected(self):

        response = self.update_profile(
            include_access=False
        )

        self.assert_unauthorized(response)

        self.update_service.assert_not_called()


    def test_malformed_access_token_rejected(self):

        response = self.update_profile(
            access_token="invalid-token"
        )

        self.assert_unauthorized(response)

        self.update_service.assert_not_called()


    def test_wrong_authorization_scheme_rejected(self):

        response = self.update_profile(
            extra_headers={
                "Authorization": (
                    f"Basic {self.access_token}"
                )
            }
        )

        self.assert_unauthorized(response)

        self.update_service.assert_not_called()


    def test_duplicate_authorization_rejected(self):

        response = self.client.patch(
            PROFILE_URL,
            json={
                "full_name": self.updated_name
            },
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

        self.assert_unauthorized(response)

        self.update_service.assert_not_called()


    def test_invalid_access_token_from_service(self):

        self.update_service.side_effect = (
            InvalidAccessToken(
                "PRIVATE_INTERNAL_FAILURE"
            )
        )

        response = self.update_profile()

        self.assert_unauthorized(response)

        self.update_service.assert_called_once()


    def test_refresh_cookie_cannot_replace_access_token(self):

        response = self.update_profile(
            include_access=False,
            extra_headers={
                "Cookie": (
                    f"{REFRESH_COOKIE_NAME}="
                    f"{self.refresh_token}"
                )
            }
        )

        self.assert_unauthorized(response)

        self.update_service.assert_not_called()


    # ======================================
    # 9. BROWSER SECURITY
    # ======================================

    def test_missing_origin_rejected(self):

        response = self.update_profile(
            include_origin=False
        )

        self.assert_forbidden(response)

        self.update_service.assert_not_called()


    def test_untrusted_origin_rejected(self):

        response = self.update_profile(
            extra_headers={
                "Origin": "https://untrusted.example"
            }
        )

        self.assert_forbidden(response)

        self.update_service.assert_not_called()


    def test_cross_site_request_rejected(self):

        response = self.update_profile(
            extra_headers={
                "Sec-Fetch-Site": "cross-site"
            }
        )

        self.assert_forbidden(response)

        self.update_service.assert_not_called()


    def test_duplicate_origin_rejected(self):

        response = self.client.patch(
            PROFILE_URL,
            json={
                "full_name": self.updated_name
            },
            headers=[
                ("Origin", BASE_URL),
                ("Origin", BASE_URL),
                (
                    "Authorization",
                    f"Bearer {self.access_token}"
                )
            ]
        )

        self.assert_forbidden(response)

        self.update_service.assert_not_called()


    def test_trusted_frontend_origin_accepted(self):

        response = self.update_profile(
            extra_headers={
                "Origin": "http://127.0.0.1:5173"
            }
        )

        self.assert_success(response)

        self.update_service.assert_called_once()


    def test_https_request_accepted(self):

        with TestClient(
            self.app,
            base_url="https://localhost",
            client=(CLIENT_IP, 12345),
            raise_server_exceptions=False
        ) as client:

            response = client.patch(
                PROFILE_URL,
                json={
                    "full_name": self.updated_name
                },
                headers={
                    "Origin": "https://localhost",
                    "Authorization": (
                        f"Bearer {self.access_token}"
                    )
                }
            )

        self.assert_success(response)


    # ======================================
    # 10. SESSION PRESERVATION
    # ======================================

    def set_existing_cookie(self):

        self.client.cookies.set(
            REFRESH_COOKIE_NAME,
            self.refresh_token,
            domain="127.0.0.1",
            path=REFRESH_COOKIE_PATH
        )


    def assert_cookie_preserved(self):

        self.assertEqual(
            self.client.cookies.get(
                REFRESH_COOKIE_NAME
            ),
            self.refresh_token
        )


    def test_successful_update_preserves_cookie(self):

        self.set_existing_cookie()

        response = self.update_profile()

        self.assert_success(response)

        self.assert_cookie_preserved()


    def test_failed_update_preserves_cookie(self):

        self.set_existing_cookie()

        self.update_service.side_effect = (
            RegistrationValidationError(
                "PRIVATE_INTERNAL_FAILURE"
            )
        )

        response = self.update_profile()

        self.assert_validation_error(response)

        self.assert_cookie_preserved()


    def test_unauthorized_update_preserves_cookie(self):

        self.set_existing_cookie()

        response = self.update_profile(
            include_access=False
        )

        self.assert_unauthorized(response)

        self.assert_cookie_preserved()


    def test_update_does_not_create_session(self):

        self.assert_success(
            self.update_profile()
        )

        self.services.sessions.login.assert_not_called()


    def test_update_does_not_rotate_credentials(self):

        self.assert_success(
            self.update_profile()
        )

        self.services.refresh_tokens.rotate.assert_not_called()


    def test_update_does_not_revoke_sessions(self):

        self.assert_success(
            self.update_profile()
        )

        self.services.session_revocation.logout_current.assert_not_called()

        self.services.session_revocation.logout_all.assert_not_called()


    # ======================================
    # 11. DATABASE AND SERVICE FAILURES
    # ======================================

    def test_database_unavailable(self):

        self.update_service.side_effect = (
            OperationalError(
                None,
                None,
                Exception(
                    "PRIVATE_INTERNAL_FAILURE"
                )
            )
        )

        response = self.update_profile()

        self.assert_error(
            response,
            503,
            "DATABASE_UNAVAILABLE"
        )


    def test_database_timeout(self):

        self.update_service.side_effect = (
            DatabaseTimeoutError(
                "PRIVATE_INTERNAL_FAILURE"
            )
        )

        response = self.update_profile()

        self.assert_error(
            response,
            503,
            "DATABASE_UNAVAILABLE"
        )


    def test_unexpected_service_failure(self):

        self.update_service.side_effect = (
            RuntimeError(
                "PRIVATE_INTERNAL_FAILURE"
            )
        )

        response = self.update_profile()

        self.assert_error(
            response,
            500,
            "INTERNAL_SERVER_ERROR"
        )


    def test_database_failure_preserves_cookie(self):

        self.set_existing_cookie()

        self.update_service.side_effect = (
            RuntimeError(
                "PRIVATE_INTERNAL_FAILURE"
            )
        )

        response = self.update_profile()

        self.assert_error(
            response,
            500,
            "INTERNAL_SERVER_ERROR"
        )

        self.assert_cookie_preserved()


    # ======================================
    # 12. HTTP METHODS AND OPENAPI
    # ======================================

    def test_unsupported_post_method_rejected(self):

        response = self.client.post(
            PROFILE_URL,
            json={
                "full_name": self.updated_name
            }
        )

        self.assert_error(
            response,
            405,
            "METHOD_NOT_ALLOWED"
        )

        self.update_service.assert_not_called()


    def test_unsupported_put_method_rejected(self):

        response = self.client.put(
            PROFILE_URL,
            json={
                "full_name": self.updated_name
            }
        )

        self.assert_error(
            response,
            405,
            "METHOD_NOT_ALLOWED"
        )

        self.update_service.assert_not_called()


    def test_openapi_get_and_patch_preserved(self):

        response = self.client.get(
            "/openapi.json"
        )

        self.assertEqual(
            response.status_code,
            200
        )

        path = response.json()[
            "paths"
        ][PROFILE_URL]

        self.assertIn("get", path)

        self.assertIn("patch", path)


    def test_openapi_update_request_schema(self):

        response = self.client.get(
            "/openapi.json"
        )

        self.assertEqual(
            response.status_code,
            200
        )

        document = response.json()

        schema = document[
            "components"
        ]["schemas"][
            "UserProfileUpdateRequest"
        ]

        self.assertEqual(
            set(schema["properties"]),
            {"full_name"}
        )

        self.assertEqual(
            set(schema["required"]),
            {"full_name"}
        )

        self.assertFalse(
            schema["additionalProperties"]
        )

        self.assertEqual(
            schema["properties"][
                "full_name"
            ]["maxLength"],
            MAX_RAW_NAME_LENGTH
        )


    def test_openapi_update_response_schema(self):

        response = self.client.get(
            "/openapi.json"
        )

        self.assertEqual(
            response.status_code,
            200
        )

        operation = response.json()[
            "paths"
        ][PROFILE_URL]["patch"]

        response_schema = operation[
            "responses"
        ]["200"]["content"][
            "application/json"
        ]["schema"]

        self.assertEqual(
            response_schema["$ref"],
            "#/components/schemas/UserProfileResponse"
        )


# ==========================================
# 13. EXECUTE AUTOMATED TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)

    print(
        "DOCUFLOW AI - PROFILE UPDATE API TESTS"
    )

    print("=" * 65)

    unittest.main(verbosity=2)