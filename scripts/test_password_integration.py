# DOCUFLOW AI - PASSWORD MANAGEMENT INTEGRATION TEST

import secrets
import unittest

from datetime import datetime
from getpass import getpass

from sqlalchemy import select, text

from backend.app.db.model_registry import (
    User,
    AuthSession,
    OTPChallenge,
    PasswordResetCredential
)

from backend.app.services.password_service import (
    PasswordService
)

from backend.app.services.token_service import (
    TokenService,
    TokenPurpose
)

from backend.app.services.auth_browser_security import (
    REFRESH_COOKIE_NAME,
    REFRESH_COOKIE_PATH
)

from backend.app.services.access_token_service import (
    InvalidAccessToken
)

from backend.app.services.password_recovery_request_service import (
    RECOVERY_MESSAGE
)

from scripts import test_login_integration as login


# ==========================================
# 1. TEST CONFIGURATION
# ==========================================

RESET_SUCCESS_MESSAGE = (
    "Password reset successfully. "
    "Please log in with your new password."
)

CHANGE_SUCCESS_MESSAGE = (
    "Password changed successfully. "
    "Please log in with your new password."
)


# ==========================================
# 2. INTEGRATION TEST CLASS
# ==========================================

class PasswordIntegrationTests(unittest.TestCase):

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

        self.passwords = PasswordService()

        self.tokens = TokenService()

        self.recovery_request_path = (
            f"{self.prefix}/auth/password/recovery/request"
        )

        self.recovery_verify_path = (
            f"{self.prefix}/auth/password/recovery/verify"
        )

        self.password_reset_path = (
            f"{self.prefix}/auth/password/reset"
        )

        self.password_change_path = (
            f"{self.prefix}/auth/password/change"
        )

        self.login_path = (
            f"{self.prefix}/auth/login"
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

        self.reset_password = (
            f"Synthetic-Reset-{secrets.token_hex(12)}!"
        )

        self.changed_password = (
            f"Synthetic-Changed-{secrets.token_hex(12)}!"
        )

        self.login_quota_used = 0


    # ======================================
    # 3. RESPONSE ASSERTION HELPERS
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


    def assert_error(
        self,
        response,
        expected_status,
        expected_code
    ):

        self.assert_status(
            response,
            expected_status
        )

        self.assert_no_store(response)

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

        self.assertNotIn(
            "set-cookie",
            response.headers
        )

        self.assertNotIn(
            self.reset_password,
            response.text
        )

        self.assertNotIn(
            self.changed_password,
            response.text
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


    def assert_message(
        self,
        response,
        expected_message
    ):

        self.assert_status(
            response,
            200
        )

        self.assert_no_store(response)

        self.assertEqual(
            response.json(),
            {"message": expected_message}
        )

        self.assertNotIn(
            self.reset_password,
            response.text
        )

        self.assertNotIn(
            self.changed_password,
            response.text
        )


    def assert_cookie_removed(
        self,
        response
    ):

        cookies = response.headers.get_list(
            "set-cookie"
        )

        matching = [
            cookie.lower()
            for cookie in cookies

            if cookie.startswith(
                f"{REFRESH_COOKIE_NAME}="
            )
        ]

        self.assertEqual(
            len(matching),
            1
        )

        cookie = matching[0]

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

        self.assertIsNone(
            self.client.cookies.get(
                REFRESH_COOKIE_NAME
            )
        )


    # ======================================
    # 4. LOGIN QUOTA PROTECTION
    # ======================================

    def reserve_test_login_attempt(self):

        self.assertLess(
            self.login_quota_used,
            5,
            "Integration test exceeded its login budget."
        )

        self.login_quota_used += 1


    def perform_login(
        self,
        *,
        remember_me=False
    ):

        self.reserve_test_login_attempt()

        result = self.fixture.perform_login(
            remember_me=remember_me
        )

        self.fixture.verify_session_persistence(
            result
        )

        return result


    # ======================================
    # 5. DATABASE PASSWORD VERIFICATION
    # ======================================

    def verify_database_password(
        self,
        expected_password,
        *,
        rejected_password=None
    ):

        with self.database.session_factory() as session:

            user = session.get(
                User,
                self.fixture.user_id
            )

            self.assertIsNotNone(user)

            self.assertEqual(
                user.email,
                self.fixture.email
            )

            self.assertTrue(
                user.is_active
            )

            self.assertIsNotNone(
                user.email_verified_at
            )

            self.assertIsNotNone(
                user.phone_verified_at
            )

            self.assertTrue(
                PasswordService.is_supported_hash(
                    user.password_hash
                )
            )

            self.assertNotEqual(
                user.password_hash,
                expected_password
            )

            self.assertTrue(
                self.passwords.verify_password(
                    expected_password,
                    user.password_hash
                )
            )

            if rejected_password is not None:

                self.assertFalse(
                    self.passwords.verify_password(
                        rejected_password,
                        user.password_hash
                    )
                )

            return user.updated_at


    # ======================================
    # 6. AUTHENTICATED SESSION VERIFICATION
    # ======================================

    def verify_access_valid(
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

        self.assert_no_store(response)

        self.assertEqual(
            response.json()["user_id"],
            str(self.fixture.user_id)
        )


    def verify_session_revoked(
        self,
        result
    ):

        with self.database.session_factory() as session:

            record = session.get(
                AuthSession,
                result["session_id"]
            )

            self.assertIsNotNone(record)

            self.assertEqual(
                record.user_id,
                self.fixture.user_id
            )

            self.assertIsNotNone(
                record.revoked_at
            )

            self.assertGreaterEqual(
                record.revoked_at,
                record.created_at
            )

        with self.assertRaises(
            InvalidAccessToken
        ):

            self.services.access_tokens.authenticate(
                result["access_token"]
            )

        profile_response = self.client.get(
            self.profile_path,
            headers={
                "Authorization": (
                    f"Bearer {result['access_token']}"
                )
            }
        )

        self.assert_unauthorized(
            profile_response
        )

        refresh_response = self.client.post(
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
            refresh_response
        )


    def verify_no_active_sessions(self):

        with self.database.session_factory() as session:

            now = session.execute(
                text("SELECT clock_timestamp()")
            ).scalar_one()

            active_sessions = session.execute(
                select(AuthSession.id).where(
                    AuthSession.user_id
                    == self.fixture.user_id,

                    AuthSession.revoked_at.is_(None),

                    AuthSession.created_at <= now,

                    AuthSession.expires_at > now
                )
            ).scalars().all()

            self.assertEqual(
                active_sessions,
                []
            )


    # ======================================
    # 7. RECOVERY REQUEST
    # ======================================

    def request_recovery(
        self,
        email=None,
        *,
        origin=None
    ):

        headers = dict(
            self.headers
        )

        if origin is not None:

            headers["Origin"] = origin

        return self.client.post(
            self.recovery_request_path,
            json={
                "email": (
                    self.fixture.email
                    if email is None
                    else email
                )
            },
            headers=headers
        )


    def get_recovery_challenge(self):

        with self.database.session_factory() as session:

            records = session.execute(
                select(OTPChallenge).where(
                    OTPChallenge.user_id
                    == self.fixture.user_id,

                    OTPChallenge.channel == "email",

                    OTPChallenge.purpose
                    == "password_reset"
                ).order_by(
                    OTPChallenge.created_at.desc()
                )
            ).scalars().all()

            self.assertTrue(records)

            challenge = records[0]

            self.assertEqual(
                challenge.destination,
                self.fixture.email
            )

            self.assertIsNone(
                challenge.pending_registration_id
            )

            return {
                "id": challenge.id,
                "created_at": challenge.created_at,
                "expires_at": challenge.expires_at,
                "failed_attempts": challenge.failed_attempts,
                "consumed_at": challenge.consumed_at,
                "invalidated_at": challenge.invalidated_at
            }


    def verify_recovery_request(self):

        response = self.request_recovery(
            origin="https://untrusted.example"
        )

        self.assert_error(
            response,
            403,
            "FORBIDDEN"
        )

        known_response = (
            self.request_recovery()
        )

        self.assert_message(
            known_response,
            RECOVERY_MESSAGE
        )

        self.assertNotIn(
            "set-cookie",
            known_response.headers
        )

        unknown_email = (
            f"unknown.{secrets.token_hex(8)}"
            "@example.com"
        )

        unknown_response = (
            self.request_recovery(
                unknown_email
            )
        )

        self.assert_message(
            unknown_response,
            RECOVERY_MESSAGE
        )

        self.assertEqual(
            known_response.json(),
            unknown_response.json()
        )

        challenge = (
            self.get_recovery_challenge()
        )

        self.assertIsNone(
            challenge["consumed_at"]
        )

        self.assertIsNone(
            challenge["invalidated_at"]
        )

        self.assertEqual(
            challenge["failed_attempts"],
            0
        )

        print(
            "PASS: Recovery request persisted "
            "in PostgreSQL."
        )

        print(
            "PASS: Known and unknown accounts "
            "receive identical response messages."
        )

        print(
            "PASS: Untrusted recovery origin rejected."
        )

        return challenge


    # ======================================
    # 8. RECEIVE RECOVERY EMAIL OTP
    # ======================================

    def receive_recovery_otp(self):

        print()

        print("=" * 65)

        print(
            "PASSWORD RECOVERY EMAIL "
            "VERIFICATION REQUIRED"
        )

        print("=" * 65)

        print(
            "Open Mailpit: http://localhost:8025"
        )

        print(
            f"Recipient: {self.fixture.email}"
        )

        print(
            "Use the newest password recovery "
            "email, not the registration email."
        )

        print("=" * 65)

        code = getpass(
            "Recovery OTP: "
        ).strip()

        self.assertRegex(
            code,
            r"^[0-9]{6}$",
            "Recovery OTP must contain six digits."
        )

        return code


    # ======================================
    # 9. RECOVERY OTP VERIFICATION
    # ======================================

    def request_recovery_verification(
        self,
        code,
        *,
        origin=None
    ):

        headers = dict(
            self.headers
        )

        if origin is not None:

            headers["Origin"] = origin

        return self.client.post(
            self.recovery_verify_path,
            json={
                "email": self.fixture.email,
                "code": code
            },
            headers=headers
        )


    def verify_recovery_otp(
        self,
        challenge
    ):

        code = self.receive_recovery_otp()

        # Construct a guaranteed incorrect OTP
        # without exposing the original code.

        wrong_code = (
            str(
                (int(code[0]) + 1) % 10
            )
            + code[1:]
        )

        wrong_response = (
            self.request_recovery_verification(
                wrong_code
            )
        )

        self.assert_unauthorized(
            wrong_response
        )

        failed_challenge = (
            self.get_recovery_challenge()
        )

        self.assertEqual(
            failed_challenge["id"],
            challenge["id"]
        )

        self.assertEqual(
            failed_challenge["failed_attempts"],
            challenge["failed_attempts"] + 1
        )

        self.assertIsNone(
            failed_challenge["consumed_at"]
        )

        print(
            "PASS: Incorrect OTP rejected."
        )

        print(
            "PASS: Failed OTP attempt persisted."
        )

        response = (
            self.request_recovery_verification(
                code
            )
        )

        self.assert_status(
            response,
            200
        )

        self.assert_no_store(response)

        self.assertNotIn(
            "set-cookie",
            response.headers
        )

        data = response.json()

        self.assertEqual(
            set(data),
            {
                "reset_token",
                "expires_at"
            }
        )

        reset_token = data[
            "reset_token"
        ]

        self.assertTrue(
            self.tokens.is_valid_token(
                reset_token
            )
        )

        expires_at = datetime.fromisoformat(
            data["expires_at"].replace(
                "Z",
                "+00:00"
            )
        )

        self.assertIsNotNone(
            expires_at.tzinfo
        )

        consumed = (
            self.get_recovery_challenge()
        )

        self.assertEqual(
            consumed["id"],
            challenge["id"]
        )

        self.assertIsNotNone(
            consumed["consumed_at"]
        )

        replay_response = (
            self.request_recovery_verification(
                code
            )
        )

        self.assert_unauthorized(
            replay_response
        )

        print(
            "PASS: Recovery OTP verified."
        )

        print(
            "PASS: Recovery OTP consumed."
        )

        print(
            "PASS: Consumed recovery OTP "
            "cannot be reused."
        )

        return {
            "reset_token": reset_token,
            "expires_at": expires_at,
            "challenge_id": challenge["id"]
        }


    # ======================================
    # 10. RESET TOKEN PERSISTENCE
    # ======================================

    def verify_reset_credential(
        self,
        result,
        *,
        consumed=False
    ):

        token_hash = self.tokens.hash_token(
            result["reset_token"],
            TokenPurpose.PASSWORD_RESET
        )

        with self.database.session_factory() as session:

            credential = session.execute(
                select(
                    PasswordResetCredential
                ).where(
                    PasswordResetCredential.token_hash
                    == token_hash
                )
            ).scalar_one()

            self.assertEqual(
                credential.user_id,
                self.fixture.user_id
            )

            self.assertEqual(
                credential.otp_challenge_id,
                result["challenge_id"]
            )

            self.assertEqual(
                credential.expires_at,
                result["expires_at"]
            )

            self.assertNotEqual(
                credential.token_hash,
                result["reset_token"]
            )

            self.assertTrue(
                self.tokens.verify_token(
                    result["reset_token"],
                    credential.token_hash,
                    TokenPurpose.PASSWORD_RESET
                )
            )

            self.assertFalse(
                self.tokens.verify_token(
                    result["reset_token"],
                    credential.token_hash,
                    TokenPurpose.ACCESS
                )
            )

            self.assertFalse(
                self.tokens.verify_token(
                    result["reset_token"],
                    credential.token_hash,
                    TokenPurpose.REFRESH
                )
            )

            self.assertIsNone(
                credential.invalidated_at
            )

            if consumed:

                self.assertIsNotNone(
                    credential.consumed_at
                )

                self.assertGreaterEqual(
                    credential.consumed_at,
                    credential.created_at
                )

            else:

                self.assertIsNone(
                    credential.consumed_at
                )

        print(
            "PASS: Reset credential persistence "
            "and purpose isolation verified."
        )


    # ======================================
    # 11. PASSWORD RESET REQUEST
    # ======================================

    def request_password_reset(
        self,
        reset_token,
        new_password,
        *,
        origin=None
    ):

        headers = dict(
            self.headers
        )

        if origin is not None:

            headers["Origin"] = origin

        return self.client.post(
            self.password_reset_path,
            json={
                "reset_token": reset_token,
                "new_password": new_password
            },
            headers=headers
        )


    # ======================================
    # 12. COMPLETE PASSWORD RESET
    # ======================================

    def verify_password_reset(
        self,
        credential,
        existing_sessions,
        original_password
    ):

        self.verify_reset_credential(
            credential,
            consumed=False
        )

        for result in existing_sessions:

            self.verify_access_valid(
                result
            )

        self.assertEqual(
            self.client.cookies.get(
                REFRESH_COOKIE_NAME
            ),
            existing_sessions[-1]["refresh_token"]
        )

        # Browser origin protection must not
        # consume the valid reset credential.

        response = self.request_password_reset(
            credential["reset_token"],
            self.reset_password,
            origin="https://untrusted.example"
        )

        self.assert_error(
            response,
            403,
            "FORBIDDEN"
        )

        self.verify_reset_credential(
            credential,
            consumed=False
        )

        # Verify successful reset using the real
        # recovery credential and PostgreSQL.

        response = self.request_password_reset(
            credential["reset_token"],
            self.reset_password
        )

        self.assert_message(
            response,
            RESET_SUCCESS_MESSAGE
        )

        self.assert_cookie_removed(
            response
        )

        self.verify_database_password(
            self.reset_password,
            rejected_password=original_password
        )

        self.verify_reset_credential(
            credential,
            consumed=True
        )

        for result in existing_sessions:

            self.verify_session_revoked(
                result
            )

        self.verify_no_active_sessions()

        print(
            "PASS: New Argon2id password "
            "persisted in PostgreSQL."
        )

        print(
            "PASS: Previous password rejected "
            "by password verification."
        )

        print(
            "PASS: All existing sessions "
            "revoked after password reset."
        )

        print(
            "PASS: Password reset cookie "
            "removal verified."
        )

        # Attempt replay using a different
        # password. The consumed credential
        # must never permit another reset.

        replay_response = (
            self.request_password_reset(
                credential["reset_token"],
                self.changed_password
            )
        )

        self.assert_unauthorized(
            replay_response
        )

        self.verify_database_password(
            self.reset_password,
            rejected_password=self.changed_password
        )

        print(
            "PASS: Consumed reset token "
            "cannot change the password again."
        )


    # ======================================
    # 13. PASSWORD CHANGE REQUEST
    # ======================================

    def request_password_change(
        self,
        access_token,
        current_password,
        new_password,
        *,
        origin=None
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

        return self.client.post(
            self.password_change_path,
            json={
                "current_password": (
                    current_password
                ),
                "new_password": (
                    new_password
                )
            },
            headers=headers
        )


    # ======================================
    # 14. PASSWORD CHANGE SECURITY
    # ======================================

    def verify_password_change_security(
        self,
        active_session
    ):

        # These requests fail before current
        # password verification, so they do not
        # consume login_email quota.

        response = self.request_password_change(
            None,
            self.reset_password,
            self.changed_password
        )

        self.assert_unauthorized(
            response
        )

        response = self.request_password_change(
            secrets.token_hex(32),
            self.reset_password,
            self.changed_password
        )

        self.assert_unauthorized(
            response
        )

        response = self.request_password_change(
            active_session["access_token"],
            self.reset_password,
            self.changed_password,
            origin="https://untrusted.example"
        )

        self.assert_error(
            response,
            403,
            "FORBIDDEN"
        )

        self.verify_database_password(
            self.reset_password,
            rejected_password=self.changed_password
        )

        self.verify_access_valid(
            active_session
        )

        print(
            "PASS: Unauthorized password "
            "change rejected."
        )

        print(
            "PASS: Untrusted password "
            "change origin rejected."
        )

        print(
            "PASS: Failed password changes "
            "preserve account state."
        )


    # ======================================
    # 15. SUCCESSFUL PASSWORD CHANGE
    # ======================================

    def verify_password_change(
        self,
        active_session
    ):

        self.verify_password_change_security(
            active_session
        )

        self.assertEqual(
            self.client.cookies.get(
                REFRESH_COOKIE_NAME
            ),
            active_session["refresh_token"]
        )

        # Current password verification uses
        # the shared login rate-limit service.

        self.reserve_test_login_attempt()

        response = (
            self.request_password_change(
                active_session["access_token"],
                self.reset_password,
                self.changed_password
            )
        )

        self.assert_message(
            response,
            CHANGE_SUCCESS_MESSAGE
        )

        self.assert_cookie_removed(
            response
        )

        self.verify_database_password(
            self.changed_password,
            rejected_password=self.reset_password
        )

        self.verify_session_revoked(
            active_session
        )

        self.verify_no_active_sessions()

        print(
            "PASS: Authenticated password "
            "change completed."
        )

        print(
            "PASS: Replacement password "
            "persisted."
        )

        print(
            "PASS: Previous password no "
            "longer matches stored hash."
        )

        print(
            "PASS: Current session revoked "
            "after password change."
        )


    # ======================================
    # 16. VERIFY RECOVERY STATE
    # ======================================

    def verify_no_outstanding_recovery(self):

        with self.database.session_factory() as session:

            credentials = session.execute(
                select(
                    PasswordResetCredential.id
                ).where(
                    PasswordResetCredential.user_id
                    == self.fixture.user_id,

                    PasswordResetCredential.consumed_at.is_(
                        None
                    ),

                    PasswordResetCredential.invalidated_at.is_(
                        None
                    )
                )
            ).scalars().all()

            self.assertEqual(
                credentials,
                []
            )

            challenges = session.execute(
                select(
                    OTPChallenge.id
                ).where(
                    OTPChallenge.user_id
                    == self.fixture.user_id,

                    OTPChallenge.purpose
                    == "password_reset",

                    OTPChallenge.consumed_at.is_(
                        None
                    ),

                    OTPChallenge.invalidated_at.is_(
                        None
                    )
                )
            ).scalars().all()

            self.assertEqual(
                challenges,
                []
            )

        print(
            "PASS: No outstanding recovery "
            "credentials remain."
        )


    # ======================================
    # 17. COMPLETE INTEGRATION WORKFLOW
    # ======================================

    def test_complete_password_workflow(self):

        print()

        print(
            "Starting real PostgreSQL "
            "password management integration..."
        )

        print()

        self.fixture.create_verified_account()

        original_password = (
            self.fixture.password
        )

        self.verify_database_password(
            original_password
        )

        # ==================================
        # LOGIN QUOTA 1: STANDARD SESSION
        # ==================================

        standard = self.perform_login(
            remember_me=False
        )

        # ==================================
        # LOGIN QUOTA 2: REMEMBER ME SESSION
        # ==================================

        remembered = self.perform_login(
            remember_me=True
        )

        self.fixture.verify_independent_sessions(
            standard,
            remembered
        )

        # ==================================
        # PASSWORD RECOVERY
        # ==================================

        challenge = (
            self.verify_recovery_request()
        )

        credential = (
            self.verify_recovery_otp(
                challenge
            )
        )

        # ==================================
        # FORGOTTEN PASSWORD RESET
        # ==================================

        self.verify_password_reset(
            credential,
            existing_sessions=[
                standard,
                remembered
            ],
            original_password=original_password
        )

        self.verify_no_outstanding_recovery()

        # ==================================
        # LOGIN QUOTA 3: RESET PASSWORD
        # ==================================

        self.fixture.password = (
            self.reset_password
        )

        after_reset = self.perform_login(
            remember_me=True
        )

        self.verify_access_valid(
            after_reset
        )

        print(
            "PASS: Login using reset "
            "password successful."
        )

        # ==================================
        # LOGIN QUOTA 4: PASSWORD CHANGE
        # ==================================

        self.verify_password_change(
            after_reset
        )

        self.verify_no_outstanding_recovery()

        # ==================================
        # LOGIN QUOTA 5: CHANGED PASSWORD
        # ==================================

        self.fixture.password = (
            self.changed_password
        )

        final_session = self.perform_login(
            remember_me=True
        )

        self.verify_access_valid(
            final_session
        )

        self.verify_database_password(
            self.changed_password,
            rejected_password=original_password
        )

        print(
            "PASS: Login using changed "
            "password successful."
        )

        # ==================================
        # FINAL SESSION CLEANUP
        # ==================================

        response = self.client.post(
            f"{self.prefix}/auth/logout-all",
            headers={
                **self.headers,
                "Authorization": (
                    f"Bearer {final_session['access_token']}"
                )
            }
        )

        self.assert_message(
            response,
            "Logged out from all devices successfully."
        )

        self.assert_cookie_removed(
            response
        )

        self.verify_session_revoked(
            final_session
        )

        self.verify_no_active_sessions()

        # Verify the workflow stays inside
        # the configured per-email quota.

        self.assertEqual(
            self.login_quota_used,
            5
        )

        self.assertEqual(
            len(self.fixture.created_session_ids),
            4
        )

        self.assertEqual(
            self.fixture.count_user_sessions(),
            4
        )

        # ==================================
        # FINAL SUMMARY
        # ==================================

        print()

        print("=" * 65)

        print(
            "PASSWORD MANAGEMENT INTEGRATION SUMMARY"
        )

        print("=" * 65)

        print(
            "PostgreSQL connectivity: VERIFIED"
        )

        print(
            "Verified synthetic account: CREATED"
        )

        print(
            "Recovery email request: VERIFIED"
        )

        print(
            "Mailpit recovery OTP delivery: VERIFIED"
        )

        print(
            "Generic recovery responses: VERIFIED"
        )

        print(
            "Incorrect recovery OTP: REJECTED"
        )

        print(
            "Failed OTP attempt persistence: VERIFIED"
        )

        print(
            "Recovery OTP consumption: VERIFIED"
        )

        print(
            "Recovery OTP replay: REJECTED"
        )

        print(
            "Reset token hashing: VERIFIED"
        )

        print(
            "Token purpose isolation: VERIFIED"
        )

        print(
            "Forgotten password reset: VERIFIED"
        )

        print(
            "Reset token consumption: VERIFIED"
        )

        print(
            "Reset token replay: REJECTED"
        )

        print(
            "Argon2id password persistence: VERIFIED"
        )

        print(
            "Password reset session revocation: VERIFIED"
        )

        print(
            "Login after password reset: VERIFIED"
        )

        print(
            "Authenticated password change: VERIFIED"
        )

        print(
            "Password change session revocation: VERIFIED"
        )

        print(
            "Login after password change: VERIFIED"
        )

        print(
            "Unauthorized password changes: REJECTED"
        )

        print(
            "Untrusted browser origins: REJECTED"
        )

        print(
            "Browser cookie removal: VERIFIED"
        )

        print(
            "Outstanding recovery credentials: NONE"
        )

        print(
            "Active sessions after final logout: NONE"
        )

        print(
            "Successful login operations: 4"
        )

        print(
            "Password change verification operations: 1"
        )

        print(
            "Total login quota consumed: 5"
        )

        print(
            "Per-email login quota: RESPECTED"
        )

        print(
            "Unexpected session creation: NONE"
        )

        print(
            "Automatic cleanup: RUNS DURING TEARDOWN"
        )

        print("=" * 65)


# ==========================================
# 18. EXECUTE INTEGRATION TEST
# ==========================================

if __name__ == "__main__":

    print("=" * 65)

    print(
        "DOCUFLOW AI - PASSWORD MANAGEMENT "
        "INTEGRATION TEST"
    )

    print("=" * 65)

    unittest.main(
        verbosity=2
    )