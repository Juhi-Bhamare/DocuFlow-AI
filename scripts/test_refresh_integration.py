# DOCUFLOW AI - REFRESH TOKEN INTEGRATION TEST

import re
import secrets
import unittest

from datetime import datetime
from uuid import UUID

from sqlalchemy import select

from backend.app.db.model_registry import (
    AuthSession,
    AuthRefreshToken
)

from backend.app.services.token_service import (
    TokenPurpose
)

from backend.app.services.auth_browser_security import (
    REFRESH_COOKIE_NAME,
    REFRESH_COOKIE_PATH
)

from backend.app.services.access_token_service import (
    InvalidAccessToken
)

from scripts import test_login_integration as login


# ==========================================
# 1. INTEGRATION TEST CONFIGURATION
# ==========================================

TOKEN_PATTERN = re.compile(
    r"^[0-9a-f]{64}$"
)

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
# 2. REFRESH INTEGRATION TEST
# ==========================================

class RefreshIntegrationTests(unittest.TestCase):

    def setUp(self):

        self.fixture = login.LoginIntegrationTests(
            methodName="test_complete_login_workflow"
        )

        self.addCleanup(
            self.fixture.doCleanups
        )

        self.fixture.setUp()

        self.application = (
            self.fixture.application
        )

        self.database = (
            self.fixture.database
        )

        self.services = (
            self.fixture.services
        )

        self.client = (
            self.fixture.client
        )

        self.tokens = (
            self.fixture.tokens
        )

        self.headers = dict(
            self.fixture.headers
        )

        self.prefix = (
            self.fixture.prefix
        )

        self.refresh_path = (
            f"{self.prefix}/auth/refresh"
        )

        self.profile_path = (
            f"{self.prefix}/auth/me"
        )

        self.assertIn(
            self.application.state.settings.app_env,
            ("development", "test")
        )


    # ======================================
    # 3. SAFE ASSERTION HELPERS
    # ======================================

    def assert_status(
        self,
        response,
        expected_status
    ):

        self.fixture.assert_status(
            response,
            expected_status
        )


    def assert_no_store(self, response):

        self.fixture.assert_no_store(
            response
        )


    def assert_unauthorized(self, response):

        self.assert_status(
            response,
            401
        )

        self.assert_no_store(
            response
        )

        self.assertEqual(
            response.json(),
            {
                "error": {
                    "code": "UNAUTHORIZED",
                    "message": (
                        "Authentication is required."
                    )
                }
            }
        )

        self.assertEqual(
            response.headers[
                "www-authenticate"
            ],
            "Bearer"
        )

        self.assertNotIn(
            "set-cookie",
            response.headers
        )


    @staticmethod
    def parse_timestamp(value):

        return datetime.fromisoformat(
            value.replace(
                "Z",
                "+00:00"
            )
        )


    # ======================================
    # 4. REFRESH REQUEST HELPER
    # ======================================

    def request_refresh(
        self,
        token,
        *,
        origin=None
    ):

        headers = dict(
            self.headers
        )

        if origin is not None:

            headers["Origin"] = origin

        headers["Cookie"] = (
            f"{REFRESH_COOKIE_NAME}={token}"
        )

        return self.client.post(
            self.refresh_path,
            headers=headers
        )


    # ======================================
    # 5. VERIFY ACCESS TOKEN
    # ======================================

    def verify_access_token(
        self,
        result
    ):

        principal = (
            self.services.access_tokens.authenticate(
                result["access_token"]
            )
        )

        self.assertEqual(
            principal.user_id,
            self.fixture.user_id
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

        response = self.client.get(
            self.profile_path,
            headers={
                "Authorization": (
                    f"Bearer {result['access_token']}"
                )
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
            UUID(response.json()["user_id"]),
            self.fixture.user_id
        )

        self.assertEqual(
            response.json()["email"],
            self.fixture.email
        )


    def verify_access_token_rejected(
        self,
        access_token
    ):

        with self.assertRaises(
            InvalidAccessToken
        ):

            self.services.access_tokens.authenticate(
                access_token
            )

        response = self.client.get(
            self.profile_path,
            headers={
                "Authorization": (
                    f"Bearer {access_token}"
                )
            }
        )

        self.assert_unauthorized(
            response
        )


    # ======================================
    # 6. PERFORM LEGITIMATE ROTATION
    # ======================================

    def perform_refresh(
        self,
        previous,
        *,
        use_cookie_jar=False
    ):

        if use_cookie_jar:

            # Use the actual TestClient cookie jar
            # rather than manually supplying a token.
            #
            # This approximates normal browser
            # refresh-cookie transmission.

            response = self.client.post(
                self.refresh_path,
                headers=self.headers
            )

        else:

            response = self.request_refresh(
                previous["refresh_token"]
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
            EXPECTED_RESPONSE_FIELDS
        )

        self.assertEqual(
            UUID(data["user_id"]),
            self.fixture.user_id
        )

        self.assertEqual(
            UUID(data["session_id"]),
            previous["session_id"]
        )

        self.assertEqual(
            data["token_type"],
            "bearer"
        )

        self.assertIs(
            data["remember_me"],
            previous["remember_me"]
        )

        access_token = data[
            "access_token"
        ]

        refresh_token = response.cookies.get(
            REFRESH_COOKIE_NAME
        )

        self.assertIsNotNone(
            refresh_token
        )

        self.assertTrue(
            TOKEN_PATTERN.fullmatch(
                access_token
            )
        )

        self.assertTrue(
            TOKEN_PATTERN.fullmatch(
                refresh_token
            )
        )

        self.assertNotEqual(
            access_token,
            previous["access_token"]
        )

        self.assertNotEqual(
            refresh_token,
            previous["refresh_token"]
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
            previous["refresh_token"],
            response.text
        )

        self.assertNotIn(
            previous["access_token"],
            response.text
        )

        access_expires_at = (
            self.parse_timestamp(
                data["access_expires_at"]
            )
        )

        session_expires_at = (
            self.parse_timestamp(
                data["session_expires_at"]
            )
        )

        self.assertEqual(
            session_expires_at,
            previous["session_expires_at"]
        )

        self.assertGreaterEqual(
            access_expires_at,
            previous["access_expires_at"]
        )

        self.assertLessEqual(
            access_expires_at,
            session_expires_at
        )

        self.verify_cookie_attributes(
            response,
            previous["remember_me"]
        )

        result = {
            "session_id": (
                UUID(data["session_id"])
            ),
            "access_token": access_token,
            "refresh_token": refresh_token,
            "access_expires_at": (
                access_expires_at
            ),
            "session_expires_at": (
                session_expires_at
            ),
            "remember_me": (
                data["remember_me"]
            )
        }

        self.verify_access_token_rejected(
            previous["access_token"]
        )

        self.verify_access_token(
            result
        )

        print(
            "PASS: Credentials rotated and previous "
            "access token invalidated."
        )

        return result


    # ======================================
    # 7. COOKIE SECURITY VERIFICATION
    # ======================================

    def verify_cookie_attributes(
        self,
        response,
        remember_me
    ):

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


    # ======================================
    # 8. VERIFY DATABASE TOKEN ROTATION
    # ======================================

    def verify_rotation_persistence(
        self,
        current,
        previous_results
    ):

        with self.database.session_factory() as session:

            auth_session = session.get(
                AuthSession,
                current["session_id"]
            )

            self.assertIsNotNone(
                auth_session
            )

            self.assertEqual(
                auth_session.user_id,
                self.fixture.user_id
            )

            self.assertIsNone(
                auth_session.revoked_at
            )

            self.assertEqual(
                auth_session.remember_me,
                current["remember_me"]
            )

            self.assertEqual(
                auth_session.expires_at,
                current["session_expires_at"]
            )

            self.assertEqual(
                auth_session.access_expires_at,
                current["access_expires_at"]
            )

            expected_session_lifetime = (
                self.services.settings
                .remember_me_session_lifetime_seconds

                if current["remember_me"]

                else self.services.settings
                .standard_session_lifetime_seconds
            )

            actual_session_lifetime = (
                auth_session.expires_at
                - auth_session.created_at
            ).total_seconds()

            self.assertEqual(
                actual_session_lifetime,
                expected_session_lifetime
            )

            self.assertNotEqual(
                auth_session.access_token_hash,
                current["access_token"]
            )

            self.assertTrue(
                self.tokens.verify_token(
                    current["access_token"],
                    auth_session.access_token_hash,
                    TokenPurpose.ACCESS
                )
            )

            records = session.execute(
                select(AuthRefreshToken).where(
                    AuthRefreshToken.session_id
                    == auth_session.id
                )
            ).scalars().all()

            self.assertEqual(
                len(records),
                len(previous_results) + 1
            )

            unused_records = [
                record
                for record in records
                if record.used_at is None
            ]

            used_records = [
                record
                for record in records
                if record.used_at is not None
            ]

            self.assertEqual(
                len(unused_records),
                1
            )

            self.assertEqual(
                len(used_records),
                len(previous_results)
            )

            active_record = (
                unused_records[0]
            )

            self.assertNotEqual(
                active_record.token_hash,
                current["refresh_token"]
            )

            self.assertTrue(
                self.tokens.verify_token(
                    current["refresh_token"],
                    active_record.token_hash,
                    TokenPurpose.REFRESH
                )
            )

            self.assertEqual(
                active_record.expires_at,
                auth_session.expires_at
            )

            for previous in previous_results:

                old_hash = (
                    self.tokens.hash_token(
                        previous["refresh_token"],
                        TokenPurpose.REFRESH
                    )
                )

                matching_records = [
                    record
                    for record in used_records

                    if record.token_hash == old_hash
                ]

                self.assertEqual(
                    len(matching_records),
                    1
                )

                record = matching_records[0]

                self.assertIsNotNone(
                    record.used_at
                )

                self.assertLessEqual(
                    record.created_at,
                    record.used_at
                )

                self.assertEqual(
                    record.expires_at,
                    auth_session.expires_at
                )

                self.assertNotEqual(
                    record.token_hash,
                    previous["refresh_token"]
                )

                self.assertFalse(
                    self.tokens.verify_token(
                        previous["access_token"],
                        auth_session.access_token_hash,
                        TokenPurpose.ACCESS
                    )
                )

            self.assertFalse(
                self.tokens.verify_token(
                    current["refresh_token"],
                    auth_session.access_token_hash,
                    TokenPurpose.ACCESS
                )
            )

            self.assertFalse(
                self.tokens.verify_token(
                    current["access_token"],
                    active_record.token_hash,
                    TokenPurpose.REFRESH
                )
            )

            access_lifetime = (
                auth_session.access_expires_at
                - active_record.created_at
            ).total_seconds()

            remaining_session_lifetime = (
                auth_session.expires_at
                - active_record.created_at
            ).total_seconds()

            self.assertEqual(
                access_lifetime,
                min(
                    self.services.settings
                    .access_token_lifetime_seconds,
                    remaining_session_lifetime
                )
            )

        print(
            "PASS: PostgreSQL token rotation, "
            "hash persistence and token history "
            "verified."
        )

        print(
            "PASS: Original absolute session "
            "expiration preserved."
        )


    # ======================================
    # 9. REJECT UNTRUSTED ORIGIN
    # ======================================

    def reject_untrusted_origin(
        self,
        current
    ):

        response = self.request_refresh(
            current["refresh_token"],
            origin="https://untrusted.example"
        )

        self.assert_status(
            response,
            403
        )

        self.assert_no_store(
            response
        )

        self.assertEqual(
            response.json()["error"]["code"],
            "FORBIDDEN"
        )

        self.assertNotIn(
            "set-cookie",
            response.headers
        )

        with self.database.session_factory() as session:

            record = session.execute(
                select(AuthRefreshToken).where(
                    AuthRefreshToken.session_id
                    == current["session_id"],

                    AuthRefreshToken.token_hash
                    == self.tokens.hash_token(
                        current["refresh_token"],
                        TokenPurpose.REFRESH
                    )
                )
            ).scalar_one()

            self.assertIsNone(
                record.used_at
            )

        self.verify_access_token(
            current
        )

        print(
            "PASS: Untrusted origin rejected "
            "without consuming the refresh token."
        )


    # ======================================
    # 10. REJECT UNKNOWN REFRESH CREDENTIAL
    # ======================================

    def reject_unknown_token(self):

        unknown_token = (
            secrets.token_hex(32)
        )

        response = self.request_refresh(
            unknown_token
        )

        self.assert_unauthorized(
            response
        )

        self.assertNotIn(
            unknown_token,
            response.text
        )

        print(
            "PASS: Unknown refresh credential "
            "rejected."
        )


    # ======================================
    # 11. VERIFY REPLAY REVOCATION
    # ======================================

    def verify_replay_revocation(
        self,
        consumed,
        current,
        independent
    ):

        self.assertEqual(
            consumed["session_id"],
            current["session_id"]
        )

        self.assertNotEqual(
            current["session_id"],
            independent["session_id"]
        )

        # Verify the replacement credential is
        # functional immediately before replay.

        self.verify_access_token(
            current
        )

        self.verify_access_token(
            independent
        )

        response = self.request_refresh(
            consumed["refresh_token"]
        )

        self.assert_unauthorized(
            response
        )

        self.assertNotIn(
            consumed["refresh_token"],
            response.text
        )

        # Revocation must be committed even
        # though the API returned HTTP 401.

        with self.database.session_factory() as session:

            compromised = session.get(
                AuthSession,
                current["session_id"]
            )

            unaffected = session.get(
                AuthSession,
                independent["session_id"]
            )

            self.assertIsNotNone(
                compromised
            )

            self.assertIsNotNone(
                unaffected
            )

            self.assertEqual(
                compromised.user_id,
                self.fixture.user_id
            )

            self.assertEqual(
                unaffected.user_id,
                self.fixture.user_id
            )

            self.assertIsNotNone(
                compromised.revoked_at
            )

            self.assertIsNone(
                unaffected.revoked_at
            )

            active_hash = (
                self.tokens.hash_token(
                    current["refresh_token"],
                    TokenPurpose.REFRESH
                )
            )

            replacement = session.execute(
                select(AuthRefreshToken).where(
                    AuthRefreshToken.session_id
                    == compromised.id,

                    AuthRefreshToken.token_hash
                    == active_hash
                )
            ).scalar_one()

            self.assertIsNone(
                replacement.used_at
            )

        # The session is revoked, so even its
        # latest unused refresh token is invalid.

        latest_refresh_response = (
            self.request_refresh(
                current["refresh_token"]
            )
        )

        self.assert_unauthorized(
            latest_refresh_response
        )

        self.verify_access_token_rejected(
            current["access_token"]
        )

        self.verify_access_token_rejected(
            consumed["access_token"]
        )

        # The separate login session must
        # continue operating normally.

        self.verify_access_token(
            independent
        )

        print(
            "PASS: Consumed refresh token replay "
            "detected."
        )

        print(
            "PASS: Compromised session revocation "
            "committed to PostgreSQL."
        )

        print(
            "PASS: Compromised session access and "
            "refresh credentials rejected."
        )

        print(
            "PASS: Independent login session "
            "remains authenticated."
        )


    # ======================================
    # 12. COMPLETE REFRESH WORKFLOW
    # ======================================

    def test_complete_refresh_workflow(self):

        print()
        print(
            "Starting real PostgreSQL refresh "
            "token integration..."
        )
        print()

        # Create a unique synthetic account
        # using the existing verified workflow.

        self.fixture.create_verified_account()

        # ==================================
        # STANDARD LOGIN AND FIRST ROTATION
        # ==================================

        standard_initial = (
            self.fixture.perform_login(
                remember_me=False
            )
        )

        self.fixture.verify_session_persistence(
            standard_initial
        )

        self.verify_access_token(
            standard_initial
        )

        self.reject_untrusted_origin(
            standard_initial
        )

        self.reject_unknown_token()

        standard_first = (
            self.perform_refresh(
                standard_initial,
                use_cookie_jar=True
            )
        )

        self.verify_rotation_persistence(
            standard_first,
            [standard_initial]
        )

        # ==================================
        # SECOND LEGITIMATE ROTATION
        # ==================================

        standard_second = (
            self.perform_refresh(
                standard_first,
                use_cookie_jar=True
            )
        )

        self.verify_rotation_persistence(
            standard_second,
            [
                standard_initial,
                standard_first
            ]
        )

        print(
            "PASS: Repeated legitimate token "
            "rotation verified."
        )

        # ==================================
        # REMEMBER ME SESSION
        # ==================================

        remembered_initial = (
            self.fixture.perform_login(
                remember_me=True
            )
        )

        self.fixture.verify_session_persistence(
            remembered_initial
        )

        self.fixture.verify_independent_sessions(
            standard_second,
            remembered_initial
        )

        remembered_first = (
            self.perform_refresh(
                remembered_initial,
                use_cookie_jar=True
            )
        )

        self.verify_rotation_persistence(
            remembered_first,
            [remembered_initial]
        )

        print(
            "PASS: Remember Me cookie and "
            "session lifetime preserved."
        )

        # ==================================
        # REPLAY AND SESSION ISOLATION
        # ==================================

        self.verify_replay_revocation(
            consumed=standard_initial,
            current=standard_second,
            independent=remembered_first
        )

        # Confirm the independent session
        # can still rotate after the replay.

        remembered_second = (
            self.perform_refresh(
                remembered_first
            )
        )

        self.verify_rotation_persistence(
            remembered_second,
            [
                remembered_initial,
                remembered_first
            ]
        )

        self.assertEqual(
            self.fixture.count_user_sessions(),
            2
        )

        print(
            "PASS: Independent session refresh "
            "successful after replay revocation."
        )

        # ==================================
        # FINAL SUMMARY
        # ==================================

        print()
        print("=" * 65)

        print(
            "REFRESH TOKEN INTEGRATION SUMMARY"
        )

        print("=" * 65)

        print("Verified test account: CREATED")

        print("PostgreSQL connectivity: VERIFIED")

        print("Standard session rotation: VERIFIED")

        print("Remember Me rotation: VERIFIED")

        print("Repeated token rotation: VERIFIED")

        print("Automatic cookie transmission: VERIFIED")

        print("Replacement cookie security: VERIFIED")

        print("Previous access token: INVALIDATED")

        print("Replacement access token: VERIFIED")

        print("Authenticated profile retrieval: VERIFIED")

        print("Consumed refresh token history: VERIFIED")

        print("Refresh token hash persistence: VERIFIED")

        print("Absolute session expiration: PRESERVED")

        print("Untrusted origin: REJECTED")

        print("Unknown refresh token: REJECTED")

        print("Refresh token replay: DETECTED")

        print("Compromised session: REVOKED")

        print("Independent session: UNAFFECTED")

        print("Unexpected session creation: NONE")

        print("Automatic cleanup: RUNS DURING TEARDOWN")

        print("=" * 65)


# ==========================================
# 13. EXECUTE INTEGRATION TEST
# ==========================================

if __name__ == "__main__":

    print("=" * 65)

    print(
        "DOCUFLOW AI - REFRESH TOKEN INTEGRATION TEST"
    )

    print("=" * 65)

    unittest.main(
        verbosity=2
    )