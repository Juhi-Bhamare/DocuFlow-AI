# DOCUFLOW AI - PROFILE AUTHORIZATION INTEGRATION TEST

import secrets
import unittest

from datetime import datetime

from sqlalchemy import select, func

from backend.app.db.model_registry import (
    User,
    AuthSession
)

from scripts import test_login_integration as login


# ==========================================
# 1. EXPECTED PUBLIC PROFILE FIELDS
# ==========================================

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
# 2. PROFILE INTEGRATION TEST
# ==========================================

class ProfileIntegrationTests(unittest.TestCase):

    def setUp(self):

        # Reuse the existing login integration
        # fixture without executing its standalone
        # test method.

        self.login_fixture = (
            login.LoginIntegrationTests(
                methodName="test_complete_login_workflow"
            )
        )

        self.addCleanup(
            self.login_fixture.doCleanups
        )

        self.login_fixture.setUp()

        self.application = (
            self.login_fixture.application
        )

        self.database = (
            self.login_fixture.database
        )

        self.services = (
            self.login_fixture.services
        )

        self.client = (
            self.login_fixture.client
        )

        self.prefix = (
            self.login_fixture.prefix
        )

        self.profile_path = (
            f"{self.prefix}/auth/me"
        )

        self.user_id = None

        self.standard = None

        self.remembered = None

    # ======================================
    # 3. RESPONSE ASSERTION HELPERS
    # ======================================

    def assert_status(
        self,
        response,
        expected_status
    ):

        self.login_fixture.assert_status(
            response,
            expected_status
        )

    def assert_no_store(
        self,
        response
    ):

        self.login_fixture.assert_no_store(
            response
        )

    def request_profile(
        self,
        access_token=None,
        *,
        params=None,
        extra_headers=None
    ):

        headers = {}

        if access_token is not None:

            headers["Authorization"] = (
                f"Bearer {access_token}"
            )

        if extra_headers is not None:

            headers.update(
                extra_headers
            )

        return self.client.get(
            self.profile_path,
            headers=headers,
            params=params
        )

    def assert_unauthorized(
        self,
        response
    ):

        self.assert_status(
            response,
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

        data = response.json()

        self.assertEqual(
            data["error"]["code"],
            "UNAUTHORIZED"
        )

        self.assertFalse(
            EXPECTED_PROFILE_FIELDS.intersection(
                data.keys()
            )
        )

        self.assertNotIn(
            self.login_fixture.email,
            response.text
        )

        self.assertNotIn(
            self.login_fixture.registration.phone_number,
            response.text
        )

        self.assertNotIn(
            "set-cookie",
            response.headers
        )

    # ======================================
    # 4. CREATE VERIFIED TEST ACCOUNT
    # ======================================

    def create_verified_account(self):

        self.login_fixture.create_verified_account()

        self.user_id = (
            self.login_fixture.user_id
        )

        self.assertIsNotNone(
            self.user_id
        )

        print(
            "PASS: Synthetic verified account "
            "ready for authorization testing."
        )

    # ======================================
    # 5. CREATE INDEPENDENT LOGIN SESSIONS
    # ======================================

    def create_login_sessions(self):

        self.standard = (
            self.login_fixture.perform_login(
                remember_me=False
            )
        )

        self.remembered = (
            self.login_fixture.perform_login(
                remember_me=True
            )
        )

        self.login_fixture.verify_session_persistence(
            self.standard
        )

        self.login_fixture.verify_session_persistence(
            self.remembered
        )

        self.login_fixture.verify_independent_sessions(
            self.standard,
            self.remembered
        )

        print(
            "PASS: Two independent authenticated "
            "sessions created."
        )

    # ======================================
    # 6. VERIFY REAL ACCESS TOKEN SERVICE
    # ======================================

    def verify_access_token_authentication(self):

        for result in (
            self.standard,
            self.remembered
        ):

            principal = (
                self.services.access_tokens.authenticate(
                    result["access_token"]
                )
            )

            self.assertEqual(
                principal.user_id,
                self.user_id
            )

            self.assertEqual(
                principal.session_id,
                result["session_id"]
            )

            self.assertEqual(
                principal.access_expires_at,
                result["access_expires_at"]
            )

            self.assertEqual(
                principal.session_expires_at,
                result["session_expires_at"]
            )

        print(
            "PASS: Real access token authentication "
            "verified against PostgreSQL."
        )

    # ======================================
    # 7. VERIFY AUTHENTICATED PROFILE
    # ======================================

    def verify_profile_response(
        self,
        result
    ):

        response = self.request_profile(
            result["access_token"]
        )

        self.assert_status(
            response,
            200
        )

        self.assert_no_store(
            response
        )

        data = response.json()

        self.assertEqual(
            set(data),
            EXPECTED_PROFILE_FIELDS
        )

        self.assertEqual(
            data["user_id"],
            str(self.user_id)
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

        self.assertNotIn(
            "set-cookie",
            response.headers
        )

        with self.database.session_factory() as session:

            user = session.get(
                User,
                self.user_id
            )

            self.assertIsNotNone(
                user
            )

            self.assertEqual(
                data["full_name"],
                user.full_name
            )

            self.assertEqual(
                data["email"],
                user.email
            )

            self.assertEqual(
                data["phone_number"],
                user.phone_number
            )

            self.assertEqual(
                data["email_verified"],
                user.email_verified_at is not None
            )

            self.assertEqual(
                data["phone_verified"],
                user.phone_verified_at is not None
            )

            self.assertEqual(
                data["is_active"],
                user.is_active
            )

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

                expected = getattr(
                    user,
                    field_name
                )

                self.assertEqual(
                    actual,
                    expected
                )

            self.assertNotIn(
                user.password_hash,
                response.text
            )

        private_values = (
            result["access_token"],
            result["refresh_token"],
            self.login_fixture.password,
            self.login_fixture.registration.registration_token
        )

        for value in private_values:

            self.assertNotIn(
                value,
                response.text
            )

        return data

    def verify_both_profiles(self):

        standard_profile = (
            self.verify_profile_response(
                self.standard
            )
        )

        remembered_profile = (
            self.verify_profile_response(
                self.remembered
            )
        )

        self.assertEqual(
            standard_profile,
            remembered_profile
        )

        print(
            "PASS: Both valid access tokens "
            "retrieve the correct user profile."
        )

        print(
            "PASS: Profile response matches "
            "actual PostgreSQL account data."
        )

        print(
            "PASS: Sensitive credentials excluded "
            "from profile responses."
        )

    # ======================================
    # 8. REJECT MISSING OR INVALID TOKENS
    # ======================================

    def reject_missing_access_token(self):

        response = self.request_profile()

        self.assert_unauthorized(
            response
        )

        print(
            "PASS: Missing access token rejected."
        )

    def reject_unknown_access_token(self):

        unknown_token = secrets.token_hex(
            32
        )

        self.assertNotIn(
            unknown_token,
            (
                self.standard["access_token"],
                self.remembered["access_token"]
            )
        )

        response = self.request_profile(
            unknown_token
        )

        self.assert_unauthorized(
            response
        )

        print(
            "PASS: Unknown access token rejected "
            "by real database authentication."
        )

    def reject_malformed_access_token(self):

        response = self.request_profile(
            "invalid-access-token"
        )

        self.assert_unauthorized(
            response
        )

        print(
            "PASS: Malformed access token rejected."
        )

    # ======================================
    # 9. VERIFY TOKEN PURPOSE ISOLATION
    # ======================================

    def reject_registration_token(self):

        registration_token = (
            self.login_fixture.registration.registration_token
        )

        response = self.request_profile(
            registration_token
        )

        self.assert_unauthorized(
            response
        )

        print(
            "PASS: Registration token cannot "
            "authenticate a user profile."
        )

    def reject_refresh_tokens(self):

        for result in (
            self.standard,
            self.remembered
        ):

            response = self.request_profile(
                result["refresh_token"]
            )

            self.assert_unauthorized(
                response
            )

        print(
            "PASS: Refresh tokens cannot "
            "authenticate a user profile."
        )

    # ======================================
    # 10. VERIFY IDENTITY ENFORCEMENT
    # ======================================

    def verify_identity_override_protection(self):

        from uuid import uuid4

        unrelated_user_id = str(
            uuid4()
        )

        unrelated_session_id = str(
            uuid4()
        )

        response = self.request_profile(
            self.standard["access_token"],
            params={
                "user_id": unrelated_user_id,
                "session_id": unrelated_session_id
            },
            extra_headers={
                "X-User-ID": unrelated_user_id,
                "X-Authenticated-User": unrelated_user_id
            }
        )

        self.assert_status(
            response,
            200
        )

        self.assert_no_store(
            response
        )

        self.assertEqual(
            response.json()["user_id"],
            str(self.user_id)
        )

        print(
            "PASS: Client-supplied user and session "
            "identifiers cannot override identity."
        )

    # ======================================
    # 11. VALIDATE SYNTHETIC USER OWNERSHIP
    # ======================================

    def lock_synthetic_user(
        self,
        session
    ):

        fixture = (
            self.login_fixture
        )

        self.assertIsNotNone(
            self.user_id
        )

        self.assertEqual(
            self.user_id,
            fixture.user_id
        )

        self.assertEqual(
            fixture.email,
            f"docuflow.integration.{fixture.run_id}@example.com"
        )

        user = session.execute(
            select(User)
            .where(
                User.id == self.user_id
            )
            .with_for_update()
        ).scalar_one_or_none()

        self.assertIsNotNone(
            user
        )

        self.assertEqual(
            user.email,
            fixture.email
        )

        self.assertEqual(
            user.full_name,
            fixture.registration.full_name
        )

        self.assertEqual(
            user.phone_number,
            fixture.registration.phone_number
        )

        return user

    def lock_synthetic_session(
        self,
        session,
        result
    ):

        self.lock_synthetic_user(
            session
        )

        session_id = result[
            "session_id"
        ]

        self.assertIn(
            session_id,
            self.login_fixture.created_session_ids
        )

        auth_session = session.execute(
            select(AuthSession)
            .where(
                AuthSession.id == session_id,
                AuthSession.user_id == self.user_id
            )
            .with_for_update()
        ).scalar_one_or_none()

        self.assertIsNotNone(
            auth_session
        )

        self.assertEqual(
            auth_session.user_id,
            self.user_id
        )

        self.assertIsNone(
            auth_session.revoked_at
        )

        return auth_session

    # ======================================
    # 12. VERIFY ACTUAL TOKEN EXPIRATION
    # ======================================

    def verify_expired_access_token(self):

        # Modify only the standard session
        # created by this integration test.
        #
        # Preserve the original session expiry
        # and satisfy timestamp ordering constraints.

        from datetime import timedelta

        with self.database.transaction() as session:

            auth_session = (
                self.lock_synthetic_session(
                    session,
                    self.standard
                )
            )

            now = session.execute(
                select(
                    func.clock_timestamp()
                )
            ).scalar_one()

            original_access_expiry = (
                auth_session.access_expires_at
            )

            self.assertGreater(
                original_access_expiry,
                now
            )

            self.assertLess(
                auth_session.created_at,
                now
            )

            elapsed = (
                now - auth_session.created_at
            )

            expired_at = (
                auth_session.created_at
                + elapsed / 2
            )

            self.assertGreater(
                expired_at,
                auth_session.created_at
            )

            self.assertLess(
                expired_at,
                now
            )

            auth_session.access_expires_at = (
                expired_at
            )

            session.flush()

        # The expiration change must be committed
        # before performing the HTTP request.

        try:

            response = self.request_profile(
                self.standard["access_token"]
            )

            self.assert_unauthorized(
                response
            )

            # Expiring one session must not affect
            # another independent valid session.

            self.verify_profile_response(
                self.remembered
            )

            print(
                "PASS: Actually expired access token "
                "rejected by PostgreSQL."
            )

            print(
                "PASS: Independent session remains "
                "authenticated after token expiration."
            )

        finally:

            # Restore the original expiry so that
            # the standard session can be used for
            # the separate revocation test.

            with self.database.transaction() as session:

                auth_session = (
                    self.lock_synthetic_session(
                        session,
                        self.standard
                    )
                )

                auth_session.access_expires_at = (
                    original_access_expiry
                )

                session.flush()

        self.verify_profile_response(
            self.standard
        )

        print(
            "PASS: Synthetic session expiry restored "
            "for subsequent testing."
        )

    # ======================================
    # 13. VERIFY ACTUAL SESSION REVOCATION
    # ======================================

    def verify_revoked_session(self):

        with self.database.transaction() as session:

            auth_session = (
                self.lock_synthetic_session(
                    session,
                    self.standard
                )
            )

            now = session.execute(
                select(
                    func.clock_timestamp()
                )
            ).scalar_one()

            self.assertGreaterEqual(
                now,
                auth_session.created_at
            )

            self.assertLess(
                now,
                auth_session.expires_at
            )

            auth_session.revoked_at = (
                now
            )

            session.flush()

        # Test the committed revocation state.

        response = self.request_profile(
            self.standard["access_token"]
        )

        self.assert_unauthorized(
            response
        )

        print(
            "PASS: Actually revoked session "
            "rejected by PostgreSQL."
        )

        self.verify_profile_response(
            self.remembered
        )

        print(
            "PASS: Revoking one session does not "
            "invalidate the independent session."
        )

    # ======================================
    # 14. VERIFY INACTIVE ACCOUNT REJECTION
    # ======================================

    def verify_inactive_account(self):

        with self.database.transaction() as session:

            user = self.lock_synthetic_user(
                session
            )

            self.assertTrue(
                user.is_active
            )

            user.is_active = False

            session.flush()

        try:

            response = self.request_profile(
                self.remembered["access_token"]
            )

            self.assert_unauthorized(
                response
            )

            print(
                "PASS: Actually inactive account "
                "rejected by PostgreSQL."
            )

        finally:

            # Restore only the synthetic user.
            # Existing sessions and all other
            # user accounts remain untouched.

            with self.database.transaction() as session:

                user = (
                    self.lock_synthetic_user(
                        session
                    )
                )

                self.assertFalse(
                    user.is_active
                )

                user.is_active = True

                session.flush()

        self.verify_profile_response(
            self.remembered
        )

        print(
            "PASS: Synthetic account activation "
            "restored for cleanup."
        )

    # ======================================
    # 15. FINAL AUTHORIZATION VERIFICATION
    # ======================================

    def verify_final_session_states(self):

        response = self.request_profile(
            self.standard["access_token"]
        )

        self.assert_unauthorized(
            response
        )

        self.verify_profile_response(
            self.remembered
        )

        self.assertEqual(
            self.login_fixture.count_user_sessions(),
            2
        )

        with self.database.session_factory() as session:

            standard_session = session.get(
                AuthSession,
                self.standard["session_id"]
            )

            remembered_session = session.get(
                AuthSession,
                self.remembered["session_id"]
            )

            self.assertIsNotNone(
                standard_session
            )

            self.assertIsNotNone(
                remembered_session
            )

            self.assertIsNotNone(
                standard_session.revoked_at
            )

            self.assertIsNone(
                remembered_session.revoked_at
            )

        print(
            "PASS: Final independent session "
            "authorization states verified."
        )

    # ======================================
    # 16. COMPLETE INTEGRATION WORKFLOW
    # ======================================

    def test_complete_profile_authorization(self):

        print()

        print(
            "Starting real PostgreSQL profile "
            "authorization integration..."
        )

        print()

        self.create_verified_account()

        self.create_login_sessions()

        self.verify_access_token_authentication()

        self.verify_both_profiles()

        self.reject_missing_access_token()

        self.reject_unknown_access_token()

        self.reject_malformed_access_token()

        self.reject_registration_token()

        self.reject_refresh_tokens()

        self.verify_identity_override_protection()

        self.verify_expired_access_token()

        self.verify_revoked_session()

        self.verify_inactive_account()

        self.verify_final_session_states()

        print()

        print("=" * 65)

        print(
            "PROFILE AUTHORIZATION INTEGRATION SUMMARY"
        )

        print("=" * 65)

        print("Verified account creation: VERIFIED")
        print("Independent login sessions: VERIFIED")
        print("Real access token authentication: VERIFIED")
        print("Protected profile retrieval: VERIFIED")
        print("PostgreSQL profile matching: VERIFIED")
        print("Sensitive credential exclusion: VERIFIED")
        print("Missing access token: REJECTED")
        print("Unknown access token: REJECTED")
        print("Malformed access token: REJECTED")
        print("Registration token authorization: BLOCKED")
        print("Refresh token authorization: BLOCKED")
        print("Client identity override: BLOCKED")
        print("Actual expired access token: REJECTED")
        print("Actual revoked session: REJECTED")
        print("Actual inactive account: REJECTED")
        print("Independent session isolation: VERIFIED")
        print("Final session states: VERIFIED")
        print("Automatic cleanup: RUNS DURING TEARDOWN")

        print("=" * 65)


# ==========================================
# 17. EXECUTE INTEGRATION TEST
# ==========================================

if __name__ == "__main__":

    print("=" * 65)

    print(
        "DOCUFLOW AI - PROFILE AUTHORIZATION "
        "INTEGRATION TEST"
    )

    print("=" * 65)

    unittest.main(verbosity=2)