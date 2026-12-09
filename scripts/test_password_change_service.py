# DOCUFLOW AI - LIVE PASSWORD CHANGE TESTS

import secrets
import unittest

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import MagicMock, patch
from uuid import uuid4

from pydantic import SecretStr
from sqlalchemy import select, delete, func, text, tuple_

from backend.app.db.model_registry import (
    User,
    AuthSession,
    AuthRefreshToken,
    OTPChallenge,
    PasswordResetCredential,
    AuthRateLimit
)

from backend.app.services.database_connection import DatabaseConnection
from backend.app.services.auth_config import AuthSettings
from backend.app.services.password_service import PasswordService
from backend.app.services.token_service import TokenService

from backend.app.services.rate_limit_service import (
    RateLimitService,
    RateLimitRequest
)

from backend.app.services.login_credential_service import (
    LoginCredentialService,
    InvalidLoginCredentials,
    LoginRateLimitError
)

from backend.app.services.auth_session_service import AuthSessionService

from backend.app.services.access_token_service import (
    AccessTokenService,
    InvalidAccessToken
)

from backend.app.services.refresh_token_service import (
    RefreshTokenService,
    InvalidRefreshToken
)

from backend.app.services.session_revocation_service import (
    SessionRevocationService
)

from backend.app.services.otp_challenge_service import OTPChallengeService

from backend.app.services.password_recovery_request_service import (
    PasswordRecoveryRequestService,
    RECOVERY_MESSAGE
)

from backend.app.services.password_recovery_verification_service import (
    PasswordRecoveryVerificationService,
    InvalidRecoveryCode
)

from backend.app.services.password_reset_service import (
    PasswordResetService,
    InvalidPasswordResetToken
)

from backend.app.services.password_change_service import (
    PasswordChangeService,
    PasswordChangeValidationError
)


EXPECTED_REVISION = "b41f5c618294"


class LivePasswordChangeTests(unittest.TestCase):

    # ======================================
    # 1. DATABASE SAFETY
    # ======================================

    @classmethod
    def setUpClass(cls):

        cls.database = DatabaseConnection()
        cls.addClassCleanup(cls.database.dispose)

        with cls.database.engine.connect() as connection:

            identity = connection.execute(
                text("""
                    SELECT
                        current_database(),
                        current_user,
                        current_schema()
                """)
            ).one()

            if tuple(identity) != (
                "docuflow_ai",
                "docuflow_app",
                "docuflow"
            ):
                raise RuntimeError(
                    "Unexpected database identity."
                )

            revision = connection.execute(
                text("""
                    SELECT version_num
                    FROM docuflow.alembic_version
                """)
            ).scalar_one()

            if revision != EXPECTED_REVISION:
                raise RuntimeError(
                    "Unexpected migration revision."
                )

        print("Database identity: VERIFIED")
        print("Migration revision: VERIFIED")

    # ======================================
    # 2. ISOLATED TEST ENVIRONMENT
    # ======================================

    def setUp(self):

        self.settings = AuthSettings(
            otp_secret_key=SecretStr(
                secrets.token_hex(32)
            )
        )

        self.rate_limiter = RateLimitService(
            database=self.database,
            secret_key=secrets.token_bytes(32)
        )

        self.passwords = PasswordService()
        self.tokens = TokenService()

        self.credentials = LoginCredentialService(
            database=self.database,
            settings=self.settings,
            rate_limiter=self.rate_limiter
        )

        self.sessions = AuthSessionService(
            database=self.database,
            settings=self.settings,
            credential_service=self.credentials
        )

        self.service = PasswordChangeService(
            database=self.database,
            settings=self.settings,
            credential_service=self.credentials
        )

        self.access = AccessTokenService(
            self.database
        )

        self.refresh = RefreshTokenService(
            self.database,
            self.settings
        )

        self.revocation = SessionRevocationService(
            self.database
        )

        self.challenges = OTPChallengeService(
            self.settings
        )

        self.email_delivery = MagicMock()

        self.recovery_request = (
            PasswordRecoveryRequestService(
                database=self.database,
                challenge_service=self.challenges,
                rate_limiter=self.rate_limiter,
                email_delivery=self.email_delivery
            )
        )

        self.recovery_verification = (
            PasswordRecoveryVerificationService(
                database=self.database,
                settings=self.settings,
                challenge_service=self.challenges,
                rate_limiter=self.rate_limiter
            )
        )

        self.reset_service = PasswordResetService(
            database=self.database,
            settings=self.settings,
            rate_limiter=self.rate_limiter
        )

        self.old_password = secrets.token_urlsafe(32)
        self.new_password = secrets.token_urlsafe(32)

        self.old_hash = self.passwords.hash_password(
            self.old_password
        )

        self.ip = "192.0.2.10"

        self.user_ids = []
        self.session_ids = set()
        self.rate_buckets = set()

        self.addCleanup(self.cleanup_records)

        for scope in (
            "login_ip",
            "password_reset_ip",
            "otp_send_ip",
            "otp_verify_ip"
        ):
            self.track_bucket(scope, self.ip)

        self.track_bucket(
            "otp_send_global",
            "email"
        )

        self.user_id, self.email = self.create_user()

        self.current = self.login()

    @staticmethod
    def database_time(session):

        return session.execute(
            text("SELECT clock_timestamp()")
        ).scalar_one()

    def track_bucket(self, scope, subject):

        self.rate_buckets.add((
            scope,
            self.rate_limiter.hash_subject(
                scope,
                subject
            )
        ))

    # ======================================
    # 3. CREATE SYNTHETIC VERIFIED ACCOUNT
    # ======================================

    def create_user(self):

        user_id = uuid4()

        email = (
            f"password-change-{user_id.hex}"
            "@example.com"
        )

        self.user_ids.append(user_id)

        for scope in (
            "login_email",
            "password_reset_email",
            "otp_send_destination",
            "otp_verify_destination"
        ):
            self.track_bucket(scope, email)

        candidates = [
            f"+1202555{number:04d}"
            for number in range(100, 200)
        ]

        with self.database.transaction() as session:

            used = set(
                session.execute(
                    select(User.phone_number).where(
                        User.phone_number.in_(candidates)
                    )
                ).scalars().all()
            )

            available = [
                number for number in candidates
                if number not in used
            ]

            if not available:
                raise RuntimeError(
                    "No unused synthetic phone numbers."
                )

            now = self.database_time(session)

            session.add(
                User(
                    id=user_id,
                    full_name="Synthetic Password Change User",
                    email=email,
                    phone_number=secrets.choice(available),
                    password_hash=self.old_hash,
                    email_verified_at=now,
                    phone_verified_at=now,
                    is_active=True,
                    created_at=now,
                    updated_at=now
                )
            )

        return user_id, email

    # ======================================
    # 4. AUTHENTICATION HELPERS
    # ======================================

    def login(self, password=None, email=None):

        result = self.sessions.login(
            email=self.email if email is None else email,
            password=(
                self.old_password
                if password is None
                else password
            ),
            client_ip=self.ip
        )

        self.session_ids.add(result.session_id)

        return result

    def change(self, **overrides):

        arguments = {
            "access_token": self.current.access_token,
            "current_password": self.old_password,
            "new_password": self.new_password,
            "client_ip": self.ip
        }

        arguments.update(overrides)

        return self.service.change_password(
            **arguments
        )

    def get_user(self):

        with self.database.transaction() as session:

            return session.get(
                User,
                self.user_id
            )

    def get_session(self, session_id):

        with self.database.transaction() as session:

            return session.get(
                AuthSession,
                session_id
            )

    def assert_session_revoked(self, credentials):

        record = self.get_session(
            credentials.session_id
        )

        self.assertIsNotNone(record.revoked_at)

        with self.assertRaises(InvalidAccessToken):

            self.access.authenticate(
                credentials.access_token
            )

        with self.assertRaises(InvalidRefreshToken):

            self.refresh.rotate(
                credentials.refresh_token
            )

    def assert_password_unchanged(self):

        self.assertTrue(
            self.get_user().password_hash
            == self.old_hash
        )

    # ======================================
    # 5. RECOVERY HELPERS
    # ======================================

    def request_code(self):

        self.email_delivery.reset_mock()

        response = (
            self.recovery_request.request_recovery(
                email=self.email,
                client_ip=self.ip
            )
        )

        self.assertEqual(
            response,
            RECOVERY_MESSAGE
        )

        self.email_delivery.send_otp.assert_called_once()

        return (
            self.email_delivery.send_otp
            .call_args.kwargs["code"]
        )

    def issue_reset_token(self):

        code = self.request_code()

        return (
            self.recovery_verification.verify_recovery(
                email=self.email,
                code=code,
                client_ip=self.ip
            ).reset_token
        )

    def get_credential(self):

        with self.database.transaction() as session:

            return session.execute(
                select(PasswordResetCredential).where(
                    PasswordResetCredential.user_id
                    == self.user_id
                )
            ).scalar_one()

    def get_latest_challenge(self):

        with self.database.transaction() as session:

            return session.execute(
                select(OTPChallenge)
                .where(
                    OTPChallenge.user_id == self.user_id
                )
                .order_by(
                    OTPChallenge.created_at.desc(),
                    OTPChallenge.id.desc()
                )
                .limit(1)
            ).scalar_one()

    # ======================================
    # 6. SAFE DATABASE CLEANUP
    # ======================================

    def cleanup_records(self):

        counter_condition = tuple_(
            AuthRateLimit.scope,
            AuthRateLimit.subject_hash
        ).in_(sorted(self.rate_buckets))

        with self.database.transaction() as session:

            existing_sessions = session.execute(
                select(AuthSession.id).where(
                    AuthSession.user_id.in_(self.user_ids)
                )
            ).scalars().all()

            self.session_ids.update(existing_sessions)

            session.execute(
                delete(User).where(
                    User.id.in_(self.user_ids)
                )
            )

            session.execute(
                delete(AuthRateLimit).where(
                    counter_condition
                )
            )

        targets = (
            (User, User.id.in_(self.user_ids)),
            (
                AuthSession,
                AuthSession.user_id.in_(self.user_ids)
            ),
            (
                AuthRefreshToken,
                AuthRefreshToken.session_id.in_(
                    list(self.session_ids)
                )
            ),
            (
                OTPChallenge,
                OTPChallenge.user_id.in_(self.user_ids)
            ),
            (
                PasswordResetCredential,
                PasswordResetCredential.user_id.in_(
                    self.user_ids
                )
            ),
            (
                AuthRateLimit,
                counter_condition
            )
        )

        with self.database.engine.connect() as connection:

            for model, condition in targets:

                remaining = connection.execute(
                    select(func.count())
                    .select_from(model)
                    .where(condition)
                ).scalar_one()

                self.assertEqual(
                    remaining,
                    0,
                    "Synthetic test records remain."
                )

    # ======================================
    # 7. COMPLETE PASSWORD CHANGE WORKFLOW
    # ======================================

    def test_complete_password_change(self):

        second_session = self.login()

        other_user_id, other_email = self.create_user()

        other_session = self.login(
            email=other_email
        )

        reset_token = self.issue_reset_token()

        original_challenge = self.get_latest_challenge()

        # Simulate elapsed resend cooldown while
        # preserving OTP consumption timestamps.

        with self.database.transaction() as session:

            challenge = session.get(
                OTPChallenge,
                original_challenge.id
            )

            challenge.created_at -= timedelta(
                seconds=65
            )

            challenge.expires_at = (
                challenge.created_at
                + timedelta(minutes=5)
            )

        outstanding_code = self.request_code()

        outstanding_id = (
            self.get_latest_challenge().id
        )

        self.assertNotEqual(
            outstanding_id,
            original_challenge.id
        )

        result = self.change()

        self.assertEqual(
            result.user_id,
            self.user_id
        )

        self.assertEqual(
            result.revoked_session_count,
            2
        )

        user = self.get_user()

        self.assertTrue(user.is_active)

        self.assertTrue(
            self.passwords.verify_password(
                self.new_password,
                user.password_hash
            )
        )

        self.assertFalse(
            self.passwords.verify_password(
                self.old_password,
                user.password_hash
            )
        )

        # Both existing sessions must be revoked.

        self.assert_session_revoked(self.current)
        self.assert_session_revoked(second_session)

        # Outstanding password recovery credentials
        # must no longer be usable.

        credential = self.get_credential()

        self.assertIsNotNone(
            credential.invalidated_at
        )

        self.assertIsNone(
            credential.consumed_at
        )

        outstanding = self.get_latest_challenge()

        self.assertEqual(
            outstanding.id,
            outstanding_id
        )

        self.assertIsNotNone(
            outstanding.invalidated_at
        )

        with self.assertRaises(
            InvalidPasswordResetToken
        ):

            self.reset_service.reset_password(
                reset_token=reset_token,
                new_password=secrets.token_urlsafe(32),
                client_ip=self.ip
            )

        with self.assertRaises(InvalidRecoveryCode):

            self.recovery_verification.verify_recovery(
                email=self.email,
                code=outstanding_code,
                client_ip=self.ip
            )

        # Another user's account must be unaffected.

        principal = self.access.authenticate(
            other_session.access_token
        )

        self.assertEqual(
            principal.user_id,
            other_user_id
        )

        refreshed = self.refresh.rotate(
            other_session.refresh_token
        )

        self.assertEqual(
            refreshed.user_id,
            other_user_id
        )

        # Old password no longer works.

        with self.assertRaises(
            InvalidLoginCredentials
        ):

            self.login()

        # New password works successfully.

        new_session = self.login(
            password=self.new_password
        )

        principal = self.access.authenticate(
            new_session.access_token
        )

        self.assertEqual(
            principal.user_id,
            self.user_id
        )

        print("\nOld password: REJECTED")
        print("New password: ACCEPTED")
        print("Previous sessions revoked: 2")
        print("Outstanding recovery credentials: INVALIDATED")
        print("Independent account: UNAFFECTED")

    # ======================================
    # 8. INCORRECT CURRENT PASSWORD
    # ======================================

    def test_incorrect_current_password_rejected(self):

        with self.assertRaises(
            InvalidLoginCredentials
        ):

            self.change(
                current_password=(
                    "Incorrect-Synthetic-Password!"
                )
            )

        self.assert_password_unchanged()

        self.access.authenticate(
            self.current.access_token
        )

    # ======================================
    # 9. NEW PASSWORD VALIDATION
    # ======================================

    def test_invalid_new_password_rejected(self):

        with self.assertRaises(
            PasswordChangeValidationError
        ):

            self.change(
                new_password="short"
            )

        self.assert_password_unchanged()

        self.access.authenticate(
            self.current.access_token
        )

    def test_same_password_rejected(self):

        with self.assertRaises(
            PasswordChangeValidationError
        ):

            self.change(
                new_password=self.old_password
            )

        self.assert_password_unchanged()

        self.access.authenticate(
            self.current.access_token
        )

    # ======================================
    # 10. INVALID TOKEN PROTECTION
    # ======================================

    def test_invalid_and_wrong_purpose_tokens(self):

        invalid_tokens = (
            "",
            None,
            "invalid-token",
            self.tokens.generate_token(),
            self.current.refresh_token
        )

        for token in invalid_tokens:

            with self.assertRaises(InvalidAccessToken):

                self.change(access_token=token)

        self.assert_password_unchanged()

        self.access.authenticate(
            self.current.access_token
        )

    # ======================================
    # 11. REVOKED SESSION PROTECTION
    # ======================================

    def test_revoked_session_rejected(self):

        self.assertTrue(
            self.revocation.logout_current(
                self.current.refresh_token
            )
        )

        with self.assertRaises(InvalidAccessToken):

            self.change()

        self.assert_password_unchanged()

    # ======================================
    # 12. ROTATED ACCESS TOKEN PROTECTION
    # ======================================

    def test_replaced_access_token_rejected(self):

        replacement = self.refresh.rotate(
            self.current.refresh_token
        )

        with self.assertRaises(InvalidAccessToken):

            self.change()

        self.assert_password_unchanged()

        # The replacement access token remains valid.

        result = self.change(
            access_token=replacement.access_token
        )

        self.assertEqual(
            result.user_id,
            self.user_id
        )

    # ======================================
    # 13. CONCURRENT PASSWORD CHANGES
    # ======================================

    def test_concurrent_password_change(self):

        barrier = Barrier(2)

        passwords = [
            secrets.token_urlsafe(32),
            secrets.token_urlsafe(32)
        ]

        def worker(password):

            barrier.wait(timeout=30)

            try:

                self.change(
                    new_password=password
                )

                return "success", password

            except (
                InvalidAccessToken,
                InvalidLoginCredentials
            ):

                return "rejected", password

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:

            futures = [
                executor.submit(worker, password)
                for password in passwords
            ]

            outcomes = [
                future.result(timeout=60)
                for future in futures
            ]

        self.assertCountEqual(
            [status for status, _ in outcomes],
            ["success", "rejected"]
        )

        winner = next(
            password
            for status, password in outcomes
            if status == "success"
        )

        loser = next(
            password
            for status, password in outcomes
            if status == "rejected"
        )

        user = self.get_user()

        self.assertTrue(
            self.passwords.verify_password(
                winner,
                user.password_hash
            )
        )

        self.assertFalse(
            self.passwords.verify_password(
                loser,
                user.password_hash
            )
        )

        self.assert_session_revoked(
            self.current
        )

        print("\nConcurrent password change requests: 2")
        print("Successful changes: 1")
        print("Rejected changes: 1")

    # ======================================
    # 14. ATOMIC TRANSACTION ROLLBACK
    # ======================================

    def test_failed_password_change_rolls_back(self):

        self.issue_reset_token()

        original_revoke = (
            self.service._revoke_sessions
        )

        def simulate_failure(session, user_id, now):

            original_revoke(
                session,
                user_id,
                now
            )

            raise RuntimeError(
                "SYNTHETIC_PASSWORD_CHANGE_FAILURE"
            )

        with patch.object(
            self.service,
            "_revoke_sessions",
            side_effect=simulate_failure
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                "SYNTHETIC_PASSWORD_CHANGE_FAILURE"
            ):

                self.change()

        # Password replacement must roll back.

        self.assert_password_unchanged()

        # Recovery credential invalidation
        # must also roll back.

        credential = self.get_credential()

        self.assertIsNone(
            credential.invalidated_at
        )

        self.assertIsNone(
            credential.consumed_at
        )

        # Session revocation must roll back.

        self.assertIsNone(
            self.get_session(
                self.current.session_id
            ).revoked_at
        )

        self.access.authenticate(
            self.current.access_token
        )

        # Retrying the operation must succeed.

        result = self.change()

        self.assertEqual(
            result.revoked_session_count,
            1
        )

        self.assert_session_revoked(
            self.current
        )

        self.assertIsNotNone(
            self.get_credential().invalidated_at
        )

        print("\nPassword change failure: SIMULATED")
        print("Original password preservation: VERIFIED")
        print("Recovery invalidation rollback: VERIFIED")
        print("Session revocation rollback: VERIFIED")
        print("Password change retry: VERIFIED")

    # ======================================
    # 15. PERSISTENT RATE LIMITING
    # ======================================

    def test_password_change_rate_limit(self):

        # Initial login already consumed
        # one login_email quota reservation.

        request = RateLimitRequest(
            "login_email",
            self.email
        )

        for _ in range(4):

            self.assertTrue(
                self.rate_limiter.reserve(
                    [request]
                ).allowed
            )

        with self.assertRaises(
            LoginRateLimitError
        ):

            self.change()

        self.assert_password_unchanged()

        self.access.authenticate(
            self.current.access_token
        )

        print("\nPassword change rate limiting: VERIFIED")


# ======================================
# 16. RUN LIVE TESTS
# ======================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - LIVE PASSWORD CHANGE TESTS")
    print("=" * 65, flush=True)

    test_run = unittest.main(
        verbosity=2,
        exit=False
    )

    if not test_run.result.wasSuccessful():

        raise SystemExit(1)

    print("\n" + "=" * 65)
    print("FINAL PASSWORD CHANGE TEST SUMMARY")
    print("=" * 65)

    print("Tests Passed:", test_run.result.testsRun)
    print("Tests Failed: 0")
    print("Database: PostgreSQL")
    print("Authenticated password change: VERIFIED")
    print("Old password rejection: VERIFIED")
    print("New password authentication: VERIFIED")
    print("Current password verification: VERIFIED")
    print("New password validation: VERIFIED")
    print("Same password rejection: VERIFIED")
    print("Token purpose isolation: VERIFIED")
    print("Revoked session protection: VERIFIED")
    print("Replaced access token rejection: VERIFIED")
    print("Existing session revocation: VERIFIED")
    print("Recovery credential invalidation: VERIFIED")
    print("Independent account isolation: VERIFIED")
    print("Concurrent password change protection: VERIFIED")
    print("Atomic transaction rollback: VERIFIED")
    print("Persistent rate limiting: VERIFIED")
    print("Synthetic database cleanup: VERIFIED")
    print("Real emails sent: 0")
    print("Live Password Change Tests: PASSED")
    print("=" * 65)