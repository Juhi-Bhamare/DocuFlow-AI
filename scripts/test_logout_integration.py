# DOCUFLOW AI - LOGOUT INTEGRATION TEST

import secrets
import unittest

from sqlalchemy import select, text

from backend.app.db.model_registry import (
    AuthSession,
    AuthRefreshToken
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
# 1. LOGOUT INTEGRATION TEST
# ==========================================

class LogoutIntegrationTests(unittest.TestCase):

    def setUp(self):

        self.fixture = login.LoginIntegrationTests(
            methodName="test_complete_login_workflow"
        )

        self.addCleanup(
            self.fixture.doCleanups
        )

        self.fixture.setUp()

        self.application = self.fixture.application
        self.database = self.fixture.database
        self.services = self.fixture.services
        self.client = self.fixture.client
        self.prefix = self.fixture.prefix

        self.headers = dict(
            self.fixture.headers
        )

        self.logout_path = (
            f"{self.prefix}/auth/logout"
        )

        self.logout_all_path = (
            f"{self.prefix}/auth/logout-all"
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
    # 2. RESPONSE ASSERTION HELPERS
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

        self.assert_no_store(response)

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
            response.headers["www-authenticate"],
            "Bearer"
        )

        self.assertNotIn(
            "set-cookie",
            response.headers
        )


    def assert_cookie_removed(self, response):

        cookie = response.headers[
            "set-cookie"
        ].lower()

        self.assertTrue(
            cookie.startswith(
                f"{REFRESH_COOKIE_NAME}="
            )
        )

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


    def assert_logout_success(
        self,
        response,
        *,
        all_devices=False
    ):

        self.assert_status(
            response,
            200
        )

        self.assert_no_store(response)

        expected_message = (
            "Logged out from all devices successfully."
            if all_devices
            else "Logged out successfully."
        )

        self.assertEqual(
            response.json(),
            {
                "message": expected_message
            }
        )

        self.assert_cookie_removed(
            response
        )


    # ======================================
    # 3. REQUEST HELPERS
    # ======================================

    def request_logout(
        self,
        refresh_token=None,
        *,
        origin=None,
        use_cookie_jar=False
    ):

        headers = dict(
            self.headers
        )

        if origin is not None:

            headers["Origin"] = origin

        if refresh_token is not None:

            headers["Cookie"] = (
                f"{REFRESH_COOKIE_NAME}="
                f"{refresh_token}"
            )

        elif not use_cookie_jar:

            headers["Cookie"] = ""

        return self.client.post(
            self.logout_path,
            headers=headers
        )


    def request_logout_all(
        self,
        access_token=None,
        *,
        origin=None,
        client=None,
        json=None
    ):

        headers = dict(
            self.headers
        )

        if origin is not None:

            headers["Origin"] = origin

        if access_token is not None:

            headers["Authorization"] = (
                f"Bearer {access_token}"
            )

        target_client = (
            self.client
            if client is None
            else client
        )

        arguments = {
            "headers": headers
        }

        if json is not None:

            arguments["json"] = json

        return target_client.post(
            self.logout_all_path,
            **arguments
        )


    # ======================================
    # 4. DATABASE SESSION VERIFICATION
    # ======================================

    def verify_session_state(
        self,
        result,
        *,
        revoked,
        owner_id=None
    ):

        expected_owner = (
            self.fixture.user_id
            if owner_id is None
            else owner_id
        )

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
                expected_owner
            )

            self.assertEqual(
                auth_session.expires_at,
                result["session_expires_at"]
            )

            if revoked:

                self.assertIsNotNone(
                    auth_session.revoked_at
                )

                self.assertGreaterEqual(
                    auth_session.revoked_at,
                    auth_session.created_at
                )

            else:

                self.assertIsNone(
                    auth_session.revoked_at
                )

            refresh_records = session.execute(
                select(AuthRefreshToken).where(
                    AuthRefreshToken.session_id
                    == auth_session.id
                )
            ).scalars().all()

            self.assertGreaterEqual(
                len(refresh_records),
                1
            )

            return auth_session.revoked_at


    # ======================================
    # 5. ACCESS TOKEN VERIFICATION
    # ======================================

    def verify_access_valid(
        self,
        result,
        *,
        owner_id=None,
        client=None
    ):

        expected_owner = (
            self.fixture.user_id
            if owner_id is None
            else owner_id
        )

        principal = (
            self.services.access_tokens.authenticate(
                result["access_token"]
            )
        )

        self.assertEqual(
            principal.user_id,
            expected_owner
        )

        self.assertEqual(
            principal.session_id,
            result["session_id"]
        )

        target_client = (
            self.client
            if client is None
            else client
        )

        response = target_client.get(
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

        self.assert_no_store(response)

        self.assertEqual(
            response.json()["user_id"],
            str(expected_owner)
        )


    def verify_access_rejected(
        self,
        result
    ):

        with self.assertRaises(
            InvalidAccessToken
        ):

            self.services.access_tokens.authenticate(
                result["access_token"]
            )

        response = self.client.get(
            self.profile_path,
            headers={
                "Authorization": (
                    f"Bearer {result['access_token']}"
                )
            }
        )

        self.assert_unauthorized(
            response
        )


    def verify_refresh_rejected(
        self,
        result
    ):

        response = self.client.post(
            self.refresh_path,
            headers={
                **self.headers,
                "Cookie": (
                    f"{REFRESH_COOKIE_NAME}="
                    f"{result['refresh_token']}"
                )
            }
        )

        self.assert_unauthorized(
            response
        )

        self.assertNotIn(
            result["refresh_token"],
            response.text
        )


    def verify_session_revoked(
        self,
        result
    ):

        self.verify_session_state(
            result,
            revoked=True
        )

        self.verify_access_rejected(
            result
        )

        self.verify_refresh_rejected(
            result
        )


    # ======================================
    # 6. EXPIRE TEST-OWNED ACCESS TOKEN
    # ======================================

    def expire_access_token(
        self,
        result
    ):

        self.assertIn(
            result["session_id"],
            self.fixture.created_session_ids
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

            auth_session = session.execute(
                select(AuthSession)
                .where(
                    AuthSession.id
                    == result["session_id"],

                    AuthSession.user_id
                    == self.fixture.user_id
                )
                .with_for_update()
            ).scalar_one()

            now = session.execute(
                text("SELECT clock_timestamp()")
            ).scalar_one()

            self.assertIsNone(
                auth_session.revoked_at
            )

            self.assertGreater(
                auth_session.expires_at,
                now
            )

            self.assertGreater(
                auth_session.access_expires_at,
                now
            )

            self.assertLess(
                auth_session.created_at,
                now
            )

            expired_at = (
                auth_session.created_at
                + (
                    now - auth_session.created_at
                ) / 2
            )

            auth_session.access_expires_at = (
                expired_at
            )

            session.flush()

        self.verify_access_rejected(
            result
        )

        print(
            "PASS: Synthetic access token "
            "expiration verified."
        )


    # ======================================
    # 7. COMBINED CURRENT SESSION LOGOUT
    # ======================================

    def verify_current_logout(
        self,
        current,
        independent,
        *,
        expire_access=False
    ):

        self.verify_access_valid(
            current
        )

        self.verify_access_valid(
            independent
        )

        self.assertEqual(
            self.client.cookies.get(
                REFRESH_COOKIE_NAME
            ),
            current["refresh_token"]
        )

        if expire_access:

            self.expire_access_token(
                current
            )

        # Send the real cookie jar credential
        # without an Authorization header.

        response = self.request_logout(
            use_cookie_jar=True
        )

        self.assert_logout_success(
            response
        )

        self.assertNotIn(
            current["refresh_token"],
            response.text
        )

        self.assertIsNone(
            self.client.cookies.get(
                REFRESH_COOKIE_NAME
            )
        )

        self.verify_session_revoked(
            current
        )

        self.verify_session_state(
            independent,
            revoked=False
        )

        self.verify_access_valid(
            independent
        )

        response = self.client.post(
            self.refresh_path,
            headers=self.headers
        )

        self.assert_unauthorized(
            response
        )

        print(
            "PASS: Current session revoked "
            "in PostgreSQL."
        )

        print(
            "PASS: Access and refresh "
            "credentials rejected."
        )

        print(
            "PASS: Independent session "
            "remains active."
        )

        print(
            "PASS: HTTP client refresh "
            "cookie removed."
        )

        print(
            "PASS: Automatic refresh "
            "rejected after logout."
        )

        if expire_access:

            print(
                "PASS: Logout succeeds with "
                "an expired access token."
            )


    # ======================================
    # 8. REPEATED LOGOUT SAFETY
    # ======================================

    def verify_repeated_logout(
        self,
        result
    ):

        original_revocation = (
            self.verify_session_state(
                result,
                revoked=True
            )
        )

        response = self.request_logout(
            result["refresh_token"]
        )

        self.assert_logout_success(
            response
        )

        current_revocation = (
            self.verify_session_state(
                result,
                revoked=True
            )
        )

        self.assertEqual(
            current_revocation,
            original_revocation
        )

        print(
            "PASS: Repeated logout does not "
            "modify existing revocation."
        )


    # ======================================
    # 9. INVALID AND MISSING COOKIES
    # ======================================

    def verify_invalid_cookie_logout(self):

        tokens = (
            None,
            "",
            "invalid-refresh-token",
            secrets.token_hex(32)
        )

        for token in tokens:

            response = self.request_logout(
                token
            )

            self.assert_logout_success(
                response
            )

        print(
            "PASS: Missing, malformed and unknown "
            "refresh cookies handled safely."
        )


    # ======================================
    # 10. BROWSER ORIGIN PROTECTION
    # ======================================

    def verify_untrusted_origin(
        self,
        active
    ):

        response = self.request_logout(
            active["refresh_token"],
            origin="https://untrusted.example"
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

        self.verify_session_state(
            active,
            revoked=False
        )

        response = self.request_logout_all(
            active["access_token"],
            origin="https://untrusted.example"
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

        self.verify_session_state(
            active,
            revoked=False
        )

        self.verify_access_valid(
            active
        )

        print(
            "PASS: Untrusted origin cannot "
            "revoke authentication sessions."
        )


    # ======================================
    # 11. LOGOUT ALL CREDENTIAL SECURITY
    # ======================================

    def verify_invalid_logout_all(
        self,
        active,
        revoked
    ):

        invalid_tokens = (
            None,
            "invalid-token",
            secrets.token_hex(32),
            active["refresh_token"],
            revoked["access_token"]
        )

        for token in invalid_tokens:

            response = self.request_logout_all(
                token
            )

            self.assert_unauthorized(
                response
            )

            self.verify_session_state(
                active,
                revoked=False
            )

        self.verify_access_valid(
            active
        )

        print(
            "PASS: Logout-all rejects missing, "
            "invalid, revoked and wrong-purpose "
            "credentials."
        )


    # ======================================
    # 12. SECOND ACCOUNT FIXTURE
    # ======================================

    def create_independent_account(self):

        fixture = login.LoginIntegrationTests(
            methodName="test_complete_login_workflow"
        )

        self.addCleanup(
            fixture.doCleanups
        )

        fixture.setUp()

        self.assertIsNot(
            fixture.application,
            self.application
        )

        fixture.create_verified_account()

        self.assertNotEqual(
            fixture.user_id,
            self.fixture.user_id
        )

        self.assertNotEqual(
            fixture.email,
            self.fixture.email
        )

        result = fixture.perform_login(
            remember_me=True
        )

        fixture.verify_session_persistence(
            result
        )

        self.verify_access_valid(
            result,
            owner_id=fixture.user_id,
            client=fixture.client
        )

        print(
            "PASS: Separate synthetic account "
            "created for isolation testing."
        )

        return fixture, result


    # ======================================
    # 13. LOGOUT ALL DEVICES
    # ======================================

    def verify_logout_all(
        self,
        authorizing_session,
        other_active_sessions,
        previously_revoked,
        independent_fixture,
        independent_result
    ):

        active_sessions = [
            authorizing_session,
            *other_active_sessions
        ]

        self.assertGreaterEqual(
            len(active_sessions),
            2
        )

        for result in active_sessions:

            self.verify_session_state(
                result,
                revoked=False
            )

            self.verify_access_valid(
                result
            )

        original_revocations = {}

        for result in previously_revoked:

            original_revocations[
                result["session_id"]
            ] = self.verify_session_state(
                result,
                revoked=True
            )

        # Attempt to override account ownership
        # using another synthetic user's IDs.

        response = self.request_logout_all(
            authorizing_session["access_token"],
            json={
                "user_id": str(
                    independent_fixture.user_id
                ),
                "session_id": str(
                    independent_result["session_id"]
                )
            }
        )

        self.assert_logout_success(
            response,
            all_devices=True
        )

        self.assertIsNone(
            self.client.cookies.get(
                REFRESH_COOKIE_NAME
            )
        )

        for result in active_sessions:

            self.verify_session_revoked(
                result
            )

        for result in previously_revoked:

            current_revocation = (
                self.verify_session_state(
                    result,
                    revoked=True
                )
            )

            self.assertEqual(
                current_revocation,
                original_revocations[
                    result["session_id"]
                ]
            )

        with self.database.session_factory() as session:

            now = session.execute(
                text("SELECT clock_timestamp()")
            ).scalar_one()

            remaining = session.execute(
                select(AuthSession.id).where(
                    AuthSession.user_id
                    == self.fixture.user_id,

                    AuthSession.revoked_at.is_(None),

                    AuthSession.created_at <= now,

                    AuthSession.expires_at > now
                )
            ).scalars().all()

            self.assertEqual(
                remaining,
                []
            )

        self.verify_session_state(
            independent_result,
            revoked=False,
            owner_id=independent_fixture.user_id
        )

        self.verify_access_valid(
            independent_result,
            owner_id=independent_fixture.user_id,
            client=independent_fixture.client
        )

        self.assertEqual(
            independent_fixture.client.cookies.get(
                REFRESH_COOKIE_NAME
            ),
            independent_result["refresh_token"]
        )

        print(
            "PASS: All active sessions belonging "
            "to the authenticated account revoked."
        )

        print(
            "PASS: Previously revoked sessions "
            "remain unchanged."
        )

        print(
            "PASS: Forged user and session IDs "
            "ignored."
        )

        print(
            "PASS: Separate user account "
            "remains authenticated."
        )

        print(
            "PASS: Cross-account logout "
            "isolation verified."
        )


    # ======================================
    # 14. LOGIN AFTER LOGOUT ALL
    # ======================================

    def verify_login_after_logout_all(self):

        result = self.fixture.perform_login(
            remember_me=True
        )

        self.fixture.verify_session_persistence(
            result
        )

        self.verify_access_valid(
            result
        )

        self.verify_session_state(
            result,
            revoked=False
        )

        response = self.request_logout_all(
            result["access_token"]
        )

        self.assert_logout_success(
            response,
            all_devices=True
        )

        self.verify_session_revoked(
            result
        )

        print(
            "PASS: Account can log in again "
            "after logout-all."
        )

        return result


    # ======================================
    # 15. COMPLETE LOGOUT WORKFLOW
    # ======================================

    def test_complete_logout_workflow(self):

        print()
        print(
            "Starting real PostgreSQL "
            "logout integration..."
        )
        print()

        self.fixture.create_verified_account()

        # ==================================
        # LOGIN 1: INDEPENDENT ACTIVE SESSION
        # ==================================

        standard = self.fixture.perform_login(
            remember_me=False
        )

        self.fixture.verify_session_persistence(
            standard
        )

        # ==================================
        # LOGIN 2: CURRENT REMEMBER ME SESSION
        # ==================================

        remembered = self.fixture.perform_login(
            remember_me=True
        )

        self.fixture.verify_session_persistence(
            remembered
        )

        self.fixture.verify_independent_sessions(
            standard,
            remembered
        )

        self.verify_untrusted_origin(
            remembered
        )

        # Current logout with a valid access
        # token and actual cookie jar removal.

        self.verify_current_logout(
            current=remembered,
            independent=standard,
            expire_access=False
        )

        self.verify_repeated_logout(
            remembered
        )

        self.verify_invalid_cookie_logout()

        # ==================================
        # LOGIN 3: EXPIRED ACCESS TOKEN
        # ==================================

        expired_access = self.fixture.perform_login(
            remember_me=False
        )

        self.fixture.verify_session_persistence(
            expired_access
        )

        # Combine expired access token logout
        # with current-session revocation,
        # independent-session protection and
        # cookie jar removal.

        self.verify_current_logout(
            current=expired_access,
            independent=standard,
            expire_access=True
        )

        # ==================================
        # LOGIN 4: AUTHORIZE LOGOUT ALL
        # ==================================

        authorizing = self.fixture.perform_login(
            remember_me=True
        )

        self.fixture.verify_session_persistence(
            authorizing
        )

        self.verify_invalid_logout_all(
            active=authorizing,
            revoked=remembered
        )

        # ==================================
        # SEPARATE ACCOUNT: ONE LOGIN
        # ==================================

        independent_fixture, independent_result = (
            self.create_independent_account()
        )

        self.verify_logout_all(
            authorizing_session=authorizing,

            other_active_sessions=[
                standard
            ],

            previously_revoked=[
                remembered,
                expired_access
            ],

            independent_fixture=independent_fixture,

            independent_result=independent_result
        )

        # ==================================
        # LOGIN 5: LOGIN AFTER REVOCATION
        # ==================================

        self.verify_login_after_logout_all()

        self.verify_access_valid(
            independent_result,
            owner_id=independent_fixture.user_id,
            client=independent_fixture.client
        )

        # Enforce the integration test's own
        # login budget without modifying
        # application rate-limit policies.

        self.assertEqual(
            len(self.fixture.created_session_ids),
            5
        )

        self.assertEqual(
            self.fixture.count_user_sessions(),
            5
        )

        self.assertEqual(
            len(
                independent_fixture.created_session_ids
            ),
            1
        )

        # ==================================
        # FINAL SUMMARY
        # ==================================

        print()
        print("=" * 65)

        print(
            "LOGOUT INTEGRATION SUMMARY"
        )

        print("=" * 65)

        print("PostgreSQL connectivity: VERIFIED")

        print("Verified test accounts: CREATED")

        print("Current-session logout: VERIFIED")

        print("Access token revocation: VERIFIED")

        print("Refresh token revocation: VERIFIED")

        print("Independent session protection: VERIFIED")

        print("Repeated logout safety: VERIFIED")

        print("Invalid cookie handling: VERIFIED")

        print("Untrusted origin protection: VERIFIED")

        print("Expired access token logout: VERIFIED")

        print("Client cookie removal: VERIFIED")

        print("Automatic refresh after logout: REJECTED")

        print("Invalid logout-all credentials: REJECTED")

        print("All-device logout: VERIFIED")

        print("Previously revoked sessions: PRESERVED")

        print("Forged account identity: IGNORED")

        print("Cross-account isolation: VERIFIED")

        print("Login after logout-all: VERIFIED")

        print("Primary account logins: 5")

        print("Independent account logins: 1")

        print("Per-email login quota: RESPECTED")

        print("Unexpected session creation: NONE")

        print("Automatic cleanup: RUNS DURING TEARDOWN")

        print("=" * 65)


# ==========================================
# 16. EXECUTE INTEGRATION TEST
# ==========================================

if __name__ == "__main__":

    print("=" * 65)

    print(
        "DOCUFLOW AI - LOGOUT INTEGRATION TEST"
    )

    print("=" * 65)

    unittest.main(
        verbosity=2
    )