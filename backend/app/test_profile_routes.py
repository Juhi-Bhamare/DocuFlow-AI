# DOCUFLOW AI - PROTECTED USER PROFILE API TESTS

import secrets
import unittest

from datetime import datetime, timedelta, timezone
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

from .services.auth_service_container import (
    AuthenticationServices
)

from .services.access_token_service import (
    AuthenticatedPrincipal,
    InvalidAccessToken
)

from .services.user_profile_service import (
    UserProfileResult
)

from .services.api_errors import (
    register_exception_handlers
)


# ==========================================
# 1. PROFILE ENDPOINT TEST CONFIGURATION
# ==========================================

API_PREFIX = "/api/v1"

PROFILE_PATH = f"{API_PREFIX}/auth/me"

EXPECTED_PROFILE_FIELDS = {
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


# ==========================================
# 2. PROFILE ENDPOINT TESTS
# ==========================================

class ProfileRouteTests(unittest.TestCase):

    def setUp(self):

        self.application = FastAPI()

        register_exception_handlers(
            self.application
        )

        self.application.include_router(
            router,
            prefix=API_PREFIX
        )

        # Use mocked services while preserving
        # the real authentication dependencies
        # and API response validation.

        self.services = MagicMock(
            spec=AuthenticationServices
        )

        self.services.access_tokens = MagicMock()

        self.services.user_profiles = MagicMock()

        self.application.dependency_overrides[
            get_auth_services
        ] = lambda: self.services

        self.client = TestClient(
            self.application,
            base_url="http://127.0.0.1:8000",
            client=("127.0.0.1", 12345),
            raise_server_exceptions=False
        )

        self.addCleanup(
            self.client.close
        )

        self.now = datetime.now(
            timezone.utc
        )

        self.user_id = uuid4()

        self.session_id = uuid4()

        self.access_token = (
            secrets.token_hex(32)
        )

        self.other_user_id = uuid4()

        self.principal = AuthenticatedPrincipal(
            user_id=self.user_id,
            session_id=self.session_id,

            access_expires_at=(
                self.now + timedelta(minutes=15)
            ),

            session_expires_at=(
                self.now + timedelta(hours=24)
            )
        )

        self.profile = UserProfileResult(
            user_id=self.user_id,
            full_name="Synthetic Profile User",
            email="profile@example.com",
            phone_number="+918123456789",
            email_verified=True,
            phone_verified=True,
            is_active=True,
            created_at=self.now,
            updated_at=self.now
        )

        self.services.access_tokens.authenticate.return_value = (
            self.principal
        )

        self.services.user_profiles.get_profile.return_value = (
            self.profile
        )

    # ======================================
    # 3. REUSABLE REQUEST HELPERS
    # ======================================

    def authorization_headers(
        self,
        token=None
    ):

        value = (
            self.access_token
            if token is None
            else token
        )

        return {
            "Authorization": f"Bearer {value}"
        }

    def get_profile(
        self,
        *,
        headers=None,
        params=None
    ):

        if headers is None:

            headers = (
                self.authorization_headers()
            )

        return self.client.get(
            PROFILE_PATH,
            headers=headers,
            params=params
        )

    def assert_no_store(
        self,
        response
    ):

        self.assertEqual(
            response.headers.get(
                "Cache-Control"
            ),
            "no-store"
        )

    def assert_unauthorized(
        self,
        response
    ):

        self.assertEqual(
            response.status_code,
            401
        )

        self.assert_no_store(
            response
        )

        self.assertEqual(
            response.headers.get(
                "WWW-Authenticate"
            ),
            "Bearer"
        )

        self.assertEqual(
            response.json()["error"]["code"],
            "UNAUTHORIZED"
        )

        self.assertNotIn(
            self.profile.email,
            response.text
        )

        self.assertNotIn(
            self.profile.phone_number,
            response.text
        )

        self.assertNotIn(
            self.access_token,
            response.text
        )

    # ======================================
    # 4. SUCCESSFUL PROFILE RETRIEVAL
    # ======================================

    def test_successful_profile_retrieval(self):

        response = self.get_profile()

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
            data["full_name"],
            self.profile.full_name
        )

        self.assertEqual(
            data["email"],
            self.profile.email
        )

        self.assertEqual(
            data["phone_number"],
            self.profile.phone_number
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

    def test_exact_public_response_fields(self):

        response = self.get_profile()

        self.assertEqual(
            response.status_code,
            200
        )

        self.assertEqual(
            set(response.json()),
            EXPECTED_PROFILE_FIELDS
        )

    def test_profile_timestamps_preserved(self):

        response = self.get_profile()

        self.assertEqual(
            response.status_code,
            200
        )

        data = response.json()

        for field_name in (
            "created_at",
            "updated_at"
        ):

            actual = datetime.fromisoformat(
                data[field_name].replace(
                    "Z",
                    "+00:00"
                )
            )

            self.assertEqual(
                actual,
                getattr(
                    self.profile,
                    field_name
                )
            )

    def test_profile_response_not_cached(self):

        response = self.get_profile()

        self.assertEqual(
            response.status_code,
            200
        )

        self.assert_no_store(
            response
        )

    def test_profile_does_not_issue_cookie(self):

        response = self.get_profile()

        self.assertEqual(
            response.status_code,
            200
        )

        self.assertNotIn(
            "set-cookie",
            response.headers
        )

    # ======================================
    # 5. AUTHENTICATION DEPENDENCY TESTS
    # ======================================

    def test_access_token_service_called_correctly(self):

        response = self.get_profile()

        self.assertEqual(
            response.status_code,
            200
        )

        self.services.access_tokens.authenticate.assert_called_once_with(
            self.access_token
        )

    def test_authenticated_principal_passed_to_service(self):

        response = self.get_profile()

        self.assertEqual(
            response.status_code,
            200
        )

        self.services.user_profiles.get_profile.assert_called_once_with(
            self.principal
        )

    def test_missing_authorization_rejected(self):

        response = self.get_profile(
            headers={}
        )

        self.assert_unauthorized(
            response
        )

        self.services.access_tokens.authenticate.assert_not_called()

        self.services.user_profiles.get_profile.assert_not_called()

    def test_malformed_tokens_rejected(self):

        invalid_tokens = (
            "",
            "invalid",
            "a" * 63,
            "a" * 65,
            "A" * 64,
            "g" * 64
        )

        for token in invalid_tokens:

            with self.subTest(
                token_length=len(token)
            ):

                response = self.get_profile(
                    headers=self.authorization_headers(
                        token
                    )
                )

                self.assert_unauthorized(
                    response
                )

        self.services.access_tokens.authenticate.assert_not_called()

        self.services.user_profiles.get_profile.assert_not_called()

    def test_wrong_authorization_scheme_rejected(self):

        response = self.get_profile(
            headers={
                "Authorization": (
                    f"Basic {self.access_token}"
                )
            }
        )

        self.assert_unauthorized(
            response
        )

        self.services.access_tokens.authenticate.assert_not_called()

        self.services.user_profiles.get_profile.assert_not_called()

    def test_duplicate_authorization_rejected(self):

        value = (
            f"Bearer {self.access_token}"
        )

        response = self.get_profile(
            headers=[
                ("Authorization", value),
                ("Authorization", value)
            ]
        )

        self.assert_unauthorized(
            response
        )

        self.services.access_tokens.authenticate.assert_not_called()

        self.services.user_profiles.get_profile.assert_not_called()

    def test_multiple_bearer_credentials_rejected(self):

        response = self.get_profile(
            headers={
                "Authorization": (
                    f"Bearer {self.access_token},"
                    f"Bearer {secrets.token_hex(32)}"
                )
            }
        )

        self.assert_unauthorized(
            response
        )

        self.services.access_tokens.authenticate.assert_not_called()

    def test_case_insensitive_bearer_scheme(self):

        for scheme in (
            "Bearer",
            "bearer",
            "BEARER"
        ):

            with self.subTest(
                scheme=scheme
            ):

                response = self.get_profile(
                    headers={
                        "Authorization": (
                            f"{scheme} {self.access_token}"
                        )
                    }
                )

                self.assertEqual(
                    response.status_code,
                    200
                )

    # ======================================
    # 6. INVALID SESSION TESTS
    # ======================================

    def test_unknown_access_token_rejected(self):

        self.services.access_tokens.authenticate.side_effect = (
            InvalidAccessToken(
                "Synthetic unknown token."
            )
        )

        response = self.get_profile()

        self.assert_unauthorized(
            response
        )

        self.services.user_profiles.get_profile.assert_not_called()

    def test_expired_access_token_rejected(self):

        self.services.access_tokens.authenticate.side_effect = (
            InvalidAccessToken(
                "Synthetic expired access token."
            )
        )

        response = self.get_profile()

        self.assert_unauthorized(
            response
        )

        self.services.user_profiles.get_profile.assert_not_called()

    def test_revoked_session_rejected(self):

        self.services.access_tokens.authenticate.side_effect = (
            InvalidAccessToken(
                "Synthetic revoked session."
            )
        )

        response = self.get_profile()

        self.assert_unauthorized(
            response
        )

        self.services.user_profiles.get_profile.assert_not_called()

    def test_inactive_account_rejected(self):

        self.services.access_tokens.authenticate.side_effect = (
            InvalidAccessToken(
                "Synthetic inactive account."
            )
        )

        response = self.get_profile()

        self.assert_unauthorized(
            response
        )

        self.services.user_profiles.get_profile.assert_not_called()

    def test_session_invalidated_during_profile_retrieval(self):

        # Authentication initially succeeds,
        # but the profile service detects that
        # the session is no longer eligible.

        self.services.user_profiles.get_profile.side_effect = (
            InvalidAccessToken(
                "Synthetic session invalidation."
            )
        )

        response = self.get_profile()

        self.assert_unauthorized(
            response
        )

        self.services.access_tokens.authenticate.assert_called_once_with(
            self.access_token
        )

        self.services.user_profiles.get_profile.assert_called_once_with(
            self.principal
        )

    def test_authentication_errors_are_generic(self):

        messages = (
            "PRIVATE_UNKNOWN_TOKEN",
            "PRIVATE_EXPIRED_TOKEN",
            "PRIVATE_REVOKED_SESSION",
            "PRIVATE_INACTIVE_ACCOUNT"
        )

        public_errors = []

        for message in messages:

            self.services.access_tokens.authenticate.side_effect = (
                InvalidAccessToken(message)
            )

            response = self.get_profile()

            self.assert_unauthorized(
                response
            )

            self.assertNotIn(
                message,
                response.text
            )

            public_errors.append(
                response.json()["error"]
            )

        for error in public_errors:

            self.assertEqual(
                error,
                public_errors[0]
            )

    # ======================================
    # 7. ACCOUNT IDENTITY PROTECTION
    # ======================================

    def test_query_parameter_cannot_override_user(self):

        response = self.get_profile(
            params={
                "user_id": str(
                    self.other_user_id
                )
            }
        )

        self.assertEqual(
            response.status_code,
            200
        )

        self.assertEqual(
            response.json()["user_id"],
            str(self.user_id)
        )

        self.services.user_profiles.get_profile.assert_called_once_with(
            self.principal
        )

    def test_header_cannot_override_user(self):

        headers = (
            self.authorization_headers()
        )

        headers["X-User-ID"] = str(
            self.other_user_id
        )

        headers["X-Authenticated-User"] = str(
            self.other_user_id
        )

        response = self.get_profile(
            headers=headers
        )

        self.assertEqual(
            response.status_code,
            200
        )

        self.assertEqual(
            response.json()["user_id"],
            str(self.user_id)
        )

        self.services.user_profiles.get_profile.assert_called_once_with(
            self.principal
        )

    def test_session_parameter_cannot_override_session(self):

        response = self.get_profile(
            params={
                "session_id": str(uuid4())
            }
        )

        self.assertEqual(
            response.status_code,
            200
        )

        self.services.user_profiles.get_profile.assert_called_once_with(
            self.principal
        )

    def test_identity_parameters_do_not_replace_authentication(self):

        response = self.get_profile(
            headers={
                "X-User-ID": str(self.user_id)
            },
            params={
                "user_id": str(self.user_id),
                "session_id": str(self.session_id)
            }
        )

        self.assert_unauthorized(
            response
        )

        self.services.user_profiles.get_profile.assert_not_called()

    def test_refresh_cookie_cannot_replace_access_token(self):

        response = self.get_profile(
            headers={
                "Cookie": (
                    "docuflow_refresh_token="
                    + secrets.token_hex(32)
                )
            }
        )

        self.assert_unauthorized(
            response
        )

        self.services.access_tokens.authenticate.assert_not_called()

        self.services.user_profiles.get_profile.assert_not_called()

    # ======================================
    # 8. SENSITIVE RESPONSE PROTECTION
    # ======================================

    def test_sensitive_credentials_not_returned(self):

        response = self.get_profile()

        self.assertEqual(
            response.status_code,
            200
        )

        private_fields = (
            "password",
            "password_hash",
            "access_token",
            "refresh_token",
            "access_token_hash",
            "refresh_token_hash",
            "registration_token",
            "otp_code",
            "otp_digest",
            "session_id"
        )

        data = response.json()

        for field_name in private_fields:

            self.assertNotIn(
                field_name,
                data
            )

        self.assertNotIn(
            self.access_token,
            response.text
        )

    def test_profile_does_not_require_browser_origin(self):

        # Bearer-authenticated read-only requests
        # do not depend on refresh-cookie origin
        # validation.

        response = self.get_profile()

        self.assertEqual(
            response.status_code,
            200
        )

        self.assert_no_store(
            response
        )

    # ======================================
    # 9. AUTHENTICATION SERVICE FAILURES
    # ======================================

    def test_unavailable_authentication_services(self):

        self.application.dependency_overrides.clear()

        response = self.get_profile()

        self.assertEqual(
            response.status_code,
            503
        )

        self.assert_no_store(
            response
        )

        self.services.access_tokens.authenticate.assert_not_called()

        self.services.user_profiles.get_profile.assert_not_called()

    def test_authentication_database_unavailable(self):

        self.services.access_tokens.authenticate.side_effect = (
            OperationalError(
                "SELECT synthetic",
                {},
                RuntimeError(
                    "PRIVATE_DATABASE_CONNECTION"
                )
            )
        )

        response = self.get_profile()

        self.assertEqual(
            response.status_code,
            503
        )

        self.assert_no_store(
            response
        )

        self.assertNotIn(
            "PRIVATE_DATABASE_CONNECTION",
            response.text
        )

        self.services.user_profiles.get_profile.assert_not_called()

    def test_profile_database_unavailable(self):

        self.services.user_profiles.get_profile.side_effect = (
            OperationalError(
                "SELECT synthetic",
                {},
                RuntimeError(
                    "PRIVATE_PROFILE_DATABASE"
                )
            )
        )

        response = self.get_profile()

        self.assertEqual(
            response.status_code,
            503
        )

        self.assert_no_store(
            response
        )

        self.assertNotIn(
            "PRIVATE_PROFILE_DATABASE",
            response.text
        )

    def test_profile_database_timeout(self):

        self.services.user_profiles.get_profile.side_effect = (
            DatabaseTimeoutError(
                "PRIVATE_DATABASE_TIMEOUT"
            )
        )

        response = self.get_profile()

        self.assertEqual(
            response.status_code,
            503
        )

        self.assert_no_store(
            response
        )

        self.assertNotIn(
            "PRIVATE_DATABASE_TIMEOUT",
            response.text
        )

    def test_unexpected_profile_service_failure(self):

        self.services.user_profiles.get_profile.side_effect = (
            RuntimeError(
                "PRIVATE_SERVICE_FAILURE"
            )
        )

        response = self.get_profile()

        self.assertEqual(
            response.status_code,
            500
        )

        self.assert_no_store(
            response
        )

        self.assertNotIn(
            "PRIVATE_SERVICE_FAILURE",
            response.text
        )

        self.assertNotIn(
            self.profile.email,
            response.text
        )

    # ======================================
    # 10. RESPONSE VALIDATION SAFETY
    # ======================================

    def test_invalid_profile_result_rejected(self):

        invalid_profile = UserProfileResult(
            user_id=self.user_id,
            full_name="",
            email=self.profile.email,
            phone_number=self.profile.phone_number,
            email_verified=True,
            phone_verified=True,
            is_active=True,
            created_at=self.now,
            updated_at=self.now
        )

        self.services.user_profiles.get_profile.return_value = (
            invalid_profile
        )

        response = self.get_profile()

        self.assertEqual(
            response.status_code,
            500
        )

        self.assert_no_store(
            response
        )

        self.assertNotIn(
            self.profile.email,
            response.text
        )

        self.assertNotIn(
            self.profile.phone_number,
            response.text
        )

    # ======================================
    # 11. OPENAPI DOCUMENTATION
    # ======================================

    def test_profile_route_registered_in_openapi(self):

        schema = self.application.openapi()

        self.assertIn(
            PROFILE_PATH,
            schema["paths"]
        )

        self.assertIn(
            "get",
            schema["paths"][PROFILE_PATH]
        )

    def test_profile_bearer_security_documented(self):

        schema = self.application.openapi()

        operation = schema["paths"][
            PROFILE_PATH
        ]["get"]

        self.assertIn(
            {
                "AuthenticationBearer": []
            },
            operation["security"]
        )

        security = schema["components"][
            "securitySchemes"
        ]["AuthenticationBearer"]

        self.assertEqual(
            security["type"],
            "http"
        )

        self.assertEqual(
            security["scheme"],
            "bearer"
        )

    def test_profile_response_schema_documented(self):

        schema = self.application.openapi()

        profile_schema = schema["components"][
            "schemas"
        ]["UserProfileResponse"]

        self.assertEqual(
            set(
                profile_schema["properties"]
            ),
            EXPECTED_PROFILE_FIELDS
        )

        self.assertEqual(
            set(
                profile_schema["required"]
            ),
            EXPECTED_PROFILE_FIELDS
        )


# ==========================================
# 12. EXECUTE PROFILE ENDPOINT TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - PROTECTED PROFILE API TESTS")
    print("=" * 65)

    unittest.main(verbosity=2)