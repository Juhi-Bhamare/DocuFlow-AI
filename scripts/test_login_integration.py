# DOCUFLOW AI - LOGIN INTEGRATION TEST

import re
import unittest

from datetime import datetime
from uuid import UUID

from sqlalchemy import select, text

from backend.app.db.model_registry import (
    User,
    PendingRegistration,
    AuthSession,
    AuthRefreshToken
)

from backend.app.services.token_service import (
    TokenService,
    TokenPurpose
)

from backend.app.services.auth_browser_security import (
    REFRESH_COOKIE_NAME,
    REFRESH_COOKIE_PATH
)

from scripts import test_registration_integration as registration


# ==========================================
# 1. INTEGRATION TEST CONFIGURATION
# ==========================================

TEST_ORIGIN = "http://testserver"

LOGIN_ORIGIN = "http://127.0.0.1:8000"

LOCAL_CLIENT_IP = "127.0.0.1"

TOKEN_PATTERN = re.compile(
    r"^[0-9a-f]{64}$"
)


# ==========================================
# 2. LOGIN INTEGRATION TEST
# ==========================================

class LoginIntegrationTests(unittest.TestCase):

    def setUp(self):

        # Reuse the existing registration fixture
        # without discovering or rerunning its
        # standalone unittest test method.

        self.registration = (
            registration.RegistrationIntegrationTests(
                methodName="test_complete_registration_workflow"
            )
        )

        # Register teardown before initialization
        # to protect partially initialized resources.

        self.addCleanup(
            self.registration.doCleanups
        )

        self.registration.setUp()

        self.application = (
            self.registration.application
        )

        self.database = (
            self.registration.database
        )

        self.services = (
            self.registration.services
        )

        self.prefix = (
            self.registration.prefix
        )

        self.email = (
            self.registration.email
        )

        self.password = (
            self.registration.password
        )

        self.run_id = (
            self.registration.run_id
        )

        self.user_id = None

        self.registration_id = None

        self.created_session_ids = set()

        self.tokens = TokenService()

        self.login_path = (
            f"{self.prefix}/auth/login"
        )

        self.headers = {
            "Origin": LOGIN_ORIGIN
        }

        self.assertIn(
            self.application.state.settings.app_env,
            ("development", "test")
        )

        # Cleanup runs before the application
        # lifecycle is shut down.

        self.addCleanup(
            self.cleanup_test_records
        )

        # Change only the isolated TestClient
        # transport used for login requests.
        #
        # Do not start a separate application
        # lifespan or create a second database
        # service container.

        from fastapi.testclient import TestClient

        self.client = TestClient(
            self.application,
            base_url=LOGIN_ORIGIN,
            client=(LOCAL_CLIENT_IP, 12345),
            raise_server_exceptions=False
        )

        self.addCleanup(
            self.client.close
        )

    # ======================================
    # 3. SAFE RESPONSE ASSERTIONS
    # ======================================

    def assert_status(
        self,
        response,
        expected_status
    ):

        self.registration.assert_status(
            response,
            expected_status
        )

    def assert_no_store(self, response):

        self.registration.assert_no_store(
            response
        )

    def count_user_sessions(self):

        with self.database.session_factory() as session:

            records = session.execute(
                select(AuthSession.id).where(
                    AuthSession.user_id == self.user_id
                )
            ).scalars().all()

            return len(records)

    # ======================================
    # 4. CREATE VERIFIED TEST ACCOUNT
    # ======================================

    def create_verified_account(self):

        fixture = self.registration

        fixture.check_readiness()

        fixture.start_registration()

        self.registration_id = (
            fixture.registration_id
        )

        fixture.request_email_otp()

        fixture.verify_email_otp()

        fixture.request_sms_otp()

        fixture.verify_sms_otp()

        fixture.complete_registration()

        self.user_id = fixture.user_id

        fixture.verify_database_persistence()

        self.assertIsNotNone(
            self.user_id
        )

        self.assertEqual(
            self.count_user_sessions(),
            0
        )

        print(
            "PASS: Verified synthetic login "
            "account created."
        )

    # ======================================
    # 5. REJECT INCORRECT PASSWORD
    # ======================================

    def reject_incorrect_password(self):

        before = self.count_user_sessions()

        response = self.client.post(
            self.login_path,
            headers=self.headers,
            json={
                "email": self.email,
                "password": "Incorrect-Integration-Password!",
                "remember_me": False
            }
        )

        self.assert_status(
            response,
            401
        )

        self.assert_no_store(response)

        self.assertEqual(
            response.json()["error"]["code"],
            "UNAUTHORIZED"
        )

        self.assertNotIn(
            "set-cookie",
            response.headers
        )

        self.assertEqual(
            self.count_user_sessions(),
            before
        )

        print(
            "PASS: Incorrect password rejected "
            "without creating a session."
        )

    # ======================================
    # 6. REJECT UNTRUSTED BROWSER ORIGIN
    # ======================================

    def reject_untrusted_origin(self):

        before = self.count_user_sessions()

        response = self.client.post(
            self.login_path,
            headers={
                "Origin": "https://untrusted.example"
            },
            json={
                "email": self.email,
                "password": self.password
            }
        )

        self.assert_status(
            response,
            403
        )

        self.assert_no_store(response)

        self.assertNotIn(
            "set-cookie",
            response.headers
        )

        self.assertEqual(
            self.count_user_sessions(),
            before
        )

        print(
            "PASS: Untrusted browser origin "
            "rejected without session creation."
        )

    # ======================================
    # 7. REJECT MISSING ORIGIN
    # ======================================

    def reject_missing_origin(self):

        before = self.count_user_sessions()

        response = self.client.post(
            self.login_path,
            json={
                "email": self.email,
                "password": self.password
            }
        )

        self.assert_status(
            response,
            403
        )

        self.assert_no_store(response)

        self.assertEqual(
            self.count_user_sessions(),
            before
        )

        print(
            "PASS: Missing Origin header rejected."
        )

    # ======================================
    # 8. PERFORM REAL LOGIN
    # ======================================

    def perform_login(
        self,
        *,
        remember_me
    ):

        response = self.client.post(
            self.login_path,
            headers=self.headers,
            json={
                "email": self.email,
                "password": self.password,
                "remember_me": remember_me
            }
        )

        self.assert_status(
            response,
            200
        )

        self.assert_no_store(response)

        data = response.json()

        session_id = UUID(
            data["session_id"]
        )

        self.created_session_ids.add(
            session_id
        )

        self.assertEqual(
            UUID(data["user_id"]),
            self.user_id
        )

        self.assertEqual(
            data["remember_me"],
            remember_me
        )

        self.assertEqual(
            data["token_type"],
            "bearer"
        )

        self.assertEqual(
            set(data),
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

        access_token = data[
            "access_token"
        ]

        self.assertTrue(
            TOKEN_PATTERN.fullmatch(
                access_token
            )
        )

        refresh_token = response.cookies.get(
            REFRESH_COOKIE_NAME
        )

        self.assertIsNotNone(
            refresh_token
        )

        self.assertTrue(
            TOKEN_PATTERN.fullmatch(
                refresh_token
            )
        )

        self.assertNotEqual(
            access_token,
            refresh_token
        )

        self.assertNotIn(
            refresh_token,
            response.text
        )

        self.assertNotIn(
            self.password,
            response.text
        )

        self.assertNotIn(
            "password_hash",
            data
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

        if remember_me:

            match = re.search(
                r"max-age=(\d+)",
                cookie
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
                self.services.settings
                .remember_me_session_lifetime_seconds
            )

        else:

            self.assertNotIn(
                "max-age=",
                cookie
            )

            self.assertNotIn(
                "expires=",
                cookie
            )

        login_type = (
            "Remember Me"
            if remember_me
            else "Standard"
        )

        print(
            f"PASS: {login_type} login successful."
        )

        print(
            "PASS: Access token and protected "
            "refresh cookie issued."
        )

        return {
            "session_id": session_id,
            "access_token": access_token,
            "refresh_token": refresh_token,
            "access_expires_at": datetime.fromisoformat(
                data["access_expires_at"].replace(
                    "Z",
                    "+00:00"
                )
            ),
            "session_expires_at": datetime.fromisoformat(
                data["session_expires_at"].replace(
                    "Z",
                    "+00:00"
                )
            ),
            "remember_me": remember_me
        }

    # ======================================
    # 9. VERIFY TOKEN HASH PERSISTENCE
    # ======================================

    def verify_session_persistence(
        self,
        result
    ):

        with self.database.session_factory() as session:

            auth_session = session.get(
                AuthSession,
                result["session_id"]
            )

            self.assertIsNotNone(
                auth_session
            )

            self.assertEqual(
                auth_session.user_id,
                self.user_id
            )

            self.assertEqual(
                auth_session.remember_me,
                result["remember_me"]
            )

            self.assertIsNone(
                auth_session.revoked_at
            )

            self.assertNotEqual(
                auth_session.access_token_hash,
                result["access_token"]
            )

            self.assertTrue(
                self.tokens.verify_token(
                    result["access_token"],
                    auth_session.access_token_hash,
                    TokenPurpose.ACCESS
                )
            )

            refresh_records = session.execute(
                select(AuthRefreshToken).where(
                    AuthRefreshToken.session_id
                    == auth_session.id
                )
            ).scalars().all()

            self.assertEqual(
                len(refresh_records),
                1
            )

            refresh = refresh_records[0]

            self.assertIsNone(
                refresh.used_at
            )

            self.assertNotEqual(
                refresh.token_hash,
                result["refresh_token"]
            )

            self.assertTrue(
                self.tokens.verify_token(
                    result["refresh_token"],
                    refresh.token_hash,
                    TokenPurpose.REFRESH
                )
            )

            self.assertFalse(
                self.tokens.verify_token(
                    result["refresh_token"],
                    auth_session.access_token_hash,
                    TokenPurpose.ACCESS
                )
            )

            self.assertFalse(
                self.tokens.verify_token(
                    result["access_token"],
                    refresh.token_hash,
                    TokenPurpose.REFRESH
                )
            )

            self.assertEqual(
                auth_session.access_expires_at,
                result["access_expires_at"]
            )

            self.assertEqual(
                auth_session.expires_at,
                result["session_expires_at"]
            )

            self.assertEqual(
                refresh.expires_at,
                auth_session.expires_at
            )

            self.assertLessEqual(
                auth_session.access_expires_at,
                auth_session.expires_at
            )

            settings = self.services.settings

            expected_session_lifetime = (
                settings.remember_me_session_lifetime_seconds
                if result["remember_me"]
                else settings.standard_session_lifetime_seconds
            )

            actual_session_lifetime = (
                auth_session.expires_at
                - auth_session.created_at
            ).total_seconds()

            self.assertEqual(
                actual_session_lifetime,
                expected_session_lifetime
            )

            expected_access_lifetime = min(
                settings.access_token_lifetime_seconds,
                expected_session_lifetime
            )

            actual_access_lifetime = (
                auth_session.access_expires_at
                - auth_session.created_at
            ).total_seconds()

            self.assertEqual(
                actual_access_lifetime,
                expected_access_lifetime
            )

        print(
            "PASS: Access token hash persisted "
            "in PostgreSQL."
        )

        print(
            "PASS: Refresh token hash persisted "
            "in PostgreSQL."
        )

        print(
            "PASS: Token purpose isolation verified."
        )

        print(
            "PASS: Session expiration policy verified."
        )

    # ======================================
    # 10. VERIFY INDEPENDENT SESSIONS
    # ======================================

    def verify_independent_sessions(
        self,
        first,
        second
    ):

        self.assertNotEqual(
            first["session_id"],
            second["session_id"]
        )

        self.assertNotEqual(
            first["access_token"],
            second["access_token"]
        )

        self.assertNotEqual(
            first["refresh_token"],
            second["refresh_token"]
        )

        self.assertEqual(
            self.count_user_sessions(),
            2
        )

        print(
            "PASS: Independent login sessions verified."
        )

    # ======================================
    # 11. CONTROLLED DATABASE CLEANUP
    # ======================================

    def cleanup_test_records(self):

        fixture = self.registration

        registration_id = (
            self.registration_id
            or fixture.registration_id
        )

        user_id = (
            self.user_id
            or fixture.user_id
        )

        if registration_id is None and user_id is None:

            return

        print()
        print(
            "Starting controlled integration cleanup..."
        )

        self.assertEqual(
            self.email,
            f"docuflow.integration.{self.run_id}@example.com"
        )

        with self.database.transaction() as session:

            session.execute(
                text(
                    "SET LOCAL lock_timeout = '5s'"
                )
            )

            session.execute(
                text(
                    "SET LOCAL statement_timeout = '15s'"
                )
            )

            pending = None

            user = None

            # Validate exact synthetic identities
            # before performing any deletion.

            if registration_id is not None:

                pending = session.execute(
                    select(PendingRegistration)
                    .where(
                        PendingRegistration.id
                        == registration_id
                    )
                    .with_for_update()
                ).scalar_one_or_none()

                self.assertIsNotNone(
                    pending,
                    "Expected test registration missing."
                )

                self.assertEqual(
                    pending.email,
                    self.email
                )

                self.assertEqual(
                    pending.phone_number,
                    fixture.phone_number
                )

                self.assertEqual(
                    pending.full_name,
                    fixture.full_name
                )

            if user_id is not None:

                user = session.execute(
                    select(User)
                    .where(
                        User.id == user_id
                    )
                    .with_for_update()
                ).scalar_one_or_none()

                self.assertIsNotNone(
                    user,
                    "Expected synthetic user missing."
                )

                self.assertEqual(
                    user.email,
                    self.email
                )

                self.assertEqual(
                    user.phone_number,
                    fixture.phone_number
                )

                self.assertEqual(
                    user.full_name,
                    fixture.full_name
                )

                # Check for unexpected business data
                # before deleting the synthetic user.

                document_count = session.execute(
                    text(
                        """
                        SELECT COUNT(*)
                        FROM docuflow.documents
                        WHERE user_id = :user_id
                        """
                    ),
                    {"user_id": user_id}
                ).scalar_one()

                review_count = session.execute(
                    text(
                        """
                        SELECT COUNT(*)
                        FROM docuflow.document_reviews
                        WHERE reviewer_id = :user_id
                        """
                    ),
                    {"user_id": user_id}
                ).scalar_one()

                self.assertEqual(
                    document_count,
                    0
                )

                self.assertEqual(
                    review_count,
                    0
                )

                unexpected_sessions = set(
                    session.execute(
                        select(AuthSession.id).where(
                            AuthSession.user_id == user_id
                        )
                    ).scalars().all()
                ) - self.created_session_ids

                self.assertFalse(
                    unexpected_sessions,
                    "Unexpected sessions detected. "
                    "Automatic cleanup aborted."
                )

            # Existing database foreign keys
            # handle dependent authentication
            # record removal.
            #
            # All deletions remain inside a
            # single database transaction.

            if user is not None:

                session.delete(user)

                session.flush()

            if pending is not None:

                session.delete(pending)

                session.flush()

        # Verify cleanup after the transaction commits.

        with self.database.session_factory() as session:

            if user_id is not None:

                self.assertIsNone(
                    session.get(User, user_id)
                )

                remaining_sessions = session.execute(
                    select(AuthSession.id).where(
                        AuthSession.user_id == user_id
                    )
                ).scalars().all()

                self.assertEqual(
                    len(remaining_sessions),
                    0
                )

                for session_id in self.created_session_ids:

                    remaining_refresh_tokens = session.execute(
                        select(AuthRefreshToken.id).where(
                            AuthRefreshToken.session_id
                            == session_id
                        )
                    ).scalars().all()

                    self.assertEqual(
                        len(remaining_refresh_tokens),
                        0
                    )

            if registration_id is not None:

                self.assertIsNone(
                    session.get(
                        PendingRegistration,
                        registration_id
                    )
                )

        print(
            "PASS: Synthetic user and registration "
            "cleanup verified."
        )

        print(
            "PASS: Authentication session and "
            "refresh token cleanup verified."
        )

    # ======================================
    # 12. COMPLETE LOGIN WORKFLOW
    # ======================================

    def test_complete_login_workflow(self):

        print()
        print(
            "Starting real database login integration..."
        )
        print()

        self.create_verified_account()

        self.reject_incorrect_password()

        self.reject_untrusted_origin()

        self.reject_missing_origin()

        standard = self.perform_login(
            remember_me=False
        )

        self.verify_session_persistence(
            standard
        )

        remembered = self.perform_login(
            remember_me=True
        )

        self.verify_session_persistence(
            remembered
        )

        self.verify_independent_sessions(
            standard,
            remembered
        )

        print()
        print("=" * 65)
        print("LOGIN INTEGRATION SUMMARY")
        print("=" * 65)

        print("PostgreSQL connectivity: VERIFIED")
        print("Verified account creation: VERIFIED")
        print("Incorrect password: REJECTED")
        print("Untrusted browser origin: REJECTED")
        print("Missing Origin header: REJECTED")
        print("Standard login: VERIFIED")
        print("Remember Me login: VERIFIED")
        print("Access token issuance: VERIFIED")
        print("HttpOnly refresh cookie: VERIFIED")
        print("Access token hash: VERIFIED")
        print("Refresh token hash: VERIFIED")
        print("Token purpose isolation: VERIFIED")
        print("Session expiration: VERIFIED")
        print("Independent sessions: VERIFIED")
        print("Automatic cleanup: RUNS DURING TEARDOWN")

        print("=" * 65)


# ==========================================
# 13. EXECUTE INTEGRATION TEST
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - LOGIN INTEGRATION TEST")
    print("=" * 65)

    unittest.main(verbosity=2)