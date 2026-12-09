# DOCUFLOW AI - LIVE PASSWORD RESET TESTS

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

from backend.app.services.rate_limit_service import (
    RateLimitService,
    RateLimitRequest
)

from backend.app.services.token_service import TokenService
from backend.app.services.otp_challenge_service import OTPChallengeService

from backend.app.services.password_recovery_request_service import (
    PasswordRecoveryRequestService,
    RECOVERY_MESSAGE
)

from backend.app.services.password_recovery_verification_service import (
    PasswordRecoveryVerificationService
)

from backend.app.services.password_reset_service import (
    PasswordResetService,
    InvalidPasswordResetToken,
    PasswordResetValidationError,
    PasswordResetRateLimitError
)

from backend.app.services.login_credential_service import (
    LoginCredentialService,
    InvalidLoginCredentials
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


EXPECTED_REVISION = "d84e7b9a21c3"


class LivePasswordResetTests(unittest.TestCase):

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

        self.service = PasswordResetService(
            database=self.database,
            settings=self.settings,
            rate_limiter=self.rate_limiter
        )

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

        self.access = AccessTokenService(
            self.database
        )

        self.refresh = RefreshTokenService(
            self.database,
            self.settings
        )

        self.ip = "192.0.2.10"

        self.old_password = secrets.token_urlsafe(32)
        self.new_password = secrets.token_urlsafe(32)

        self.old_hash = self.passwords.hash_password(
            self.old_password
        )

        self.user_ids = []
        self.session_ids = set()
        self.rate_buckets = set()

        self.addCleanup(self.cleanup_records)

        for scope in (
            "password_reset_ip",
            "otp_send_ip",
            "otp_verify_ip",
            "login_ip"
        ):
            self.track_bucket(scope, self.ip)

        self.track_bucket(
            "otp_send_global",
            "email"
        )

        self.user_id, self.email = self.create_user()

    @staticmethod
    def database_time(session):

        return session.execute(
            text("SELECT clock_timestamp()")
        ).scalar_one()

    def track_bucket(self, scope, subject):

        subject_hash = self.rate_limiter.hash_subject(
            scope,
            subject
        )

        self.rate_buckets.add(
            (scope, subject_hash)
        )

    # ======================================
    # 3. CREATE SYNTHETIC VERIFIED ACCOUNT
    # ======================================

    def create_user(self):

        user_id = uuid4()

        email = (
            f"password-reset-{user_id.hex}"
            "@example.com"
        )

        self.user_ids.append(user_id)

        for scope in (
            "password_reset_email",
            "otp_send_destination",
            "otp_verify_destination",
            "login_email"
        ):
            self.track_bucket(scope, email)

        candidates = [
            f"+1202555{number:04d}"
            for number in range(100, 200)
        ]

        with self.database.transaction() as session:

            used_numbers = set(
                session.execute(
                    select(User.phone_number).where(
                        User.phone_number.in_(candidates)
                    )
                ).scalars().all()
            )

            available = [
                number for number in candidates
                if number not in used_numbers
            ]

            if not available:
                raise RuntimeError(
                    "No unused synthetic phone numbers."
                )

            now = self.database_time(session)

            session.add(
                User(
                    id=user_id,
                    full_name="Synthetic Password Reset User",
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
    # 4. WORKFLOW HELPERS
    # ======================================

    def request_code(self):

        self.email_delivery.reset_mock()

        response = self.recovery_request.request_recovery(
            email=self.email,
            client_ip=self.ip
        )

        self.assertEqual(response, RECOVERY_MESSAGE)

        self.email_delivery.send_otp.assert_called_once()

        return (
            self.email_delivery.send_otp
            .call_args.kwargs["code"]
        )

    def issue_reset_token(self):

        code = self.request_code()

        return self.recovery_verification.verify_recovery(
            email=self.email,
            code=code,
            client_ip=self.ip
        ).reset_token

    def reset(self, token, password=None):

        return self.service.reset_password(
            reset_token=token,
            new_password=(
                self.new_password
                if password is None
                else password
            ),
            client_ip=self.ip
        )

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

    def get_user(self):

        with self.database.transaction() as session:

            return session.get(User, self.user_id)

    def get_credential(self):

        with self.database.transaction() as session:

            return session.execute(
                select(PasswordResetCredential)
                .where(
                    PasswordResetCredential.user_id
                    == self.user_id
                )
            ).scalar_one()

    def get_challenge(self):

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

    def assert_session_revoked(self, credentials):

        with self.database.transaction() as session:

            record = session.get(
                AuthSession,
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

    # ======================================
    # 5. SAFE CLEANUP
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
            (
                User,
                User.id.in_(self.user_ids)
            ),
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
    # 6. COMPLETE PASSWORD RESET WORKFLOW
    # ======================================

    def test_complete_password_reset_workflow(self):

        first_session = self.login()
        second_session = self.login()

        other_user_id, other_email = self.create_user()

        other_session = self.login(
            email=other_email
        )

        reset_token = self.issue_reset_token()

        original_challenge_id = (
            self.get_challenge().id
        )

        # Simulate elapsed resend cooldown.
        # Preserve the original OTP consumption time
        # and its relationship to the reset credential.

        with self.database.transaction() as session:

            challenge = session.get(
                OTPChallenge,
                original_challenge_id
            )

            challenge.created_at -= timedelta(
                seconds=65
            )

            challenge.expires_at = (
                challenge.created_at
                + timedelta(minutes=5)
            )

        # Create another outstanding recovery OTP.
        # Do not verify it.

        self.request_code()

        outstanding_id = self.get_challenge().id

        self.assertNotEqual(
            outstanding_id,
            original_challenge_id
        )

        result = self.reset(reset_token)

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

        credential = self.get_credential()

        self.assertEqual(
            credential.consumed_at,
            result.password_reset_at
        )

        outstanding = self.get_challenge()

        self.assertEqual(
            outstanding.id,
            outstanding_id
        )

        self.assertIsNotNone(
            outstanding.invalidated_at
        )

        self.assertIsNone(
            outstanding.consumed_at
        )

        self.assert_session_revoked(first_session)
        self.assert_session_revoked(second_session)

        # The other account must remain unaffected.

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

        # Old password must no longer authenticate.

        with self.assertRaises(InvalidLoginCredentials):

            self.login()

        # New password must authenticate successfully.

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

        with self.assertRaises(InvalidPasswordResetToken):

            self.reset(reset_token)

        print("\nOld password: REJECTED")
        print("New password: ACCEPTED")
        print("Previous sessions revoked: 2")
        print("Outstanding recovery OTP: INVALIDATED")
        print("Independent account: UNAFFECTED")
        print("Reset credential reuse: REJECTED")

    # ======================================
    # 7. INVALID PASSWORD PROTECTION
    # ======================================

    def test_invalid_password_preserves_reset_token(self):

        token = self.issue_reset_token()

        with self.assertRaises(
            PasswordResetValidationError
        ):

            self.reset(
                token,
                password="short"
            )

        self.assertIsNone(
            self.get_credential().consumed_at
        )

        self.assertTrue(
            self.get_user().password_hash
            == self.old_hash
        )

        # The valid credential remains usable.

        result = self.reset(token)

        self.assertEqual(
            result.user_id,
            self.user_id
        )

    # ======================================
    # 8. EXPIRED RESET TOKEN PROTECTION
    # ======================================

    def test_expired_reset_token_rejected(self):

        token = self.issue_reset_token()

        with self.database.transaction() as session:

            now = self.database_time(session)

            credential = session.execute(
                select(PasswordResetCredential).where(
                    PasswordResetCredential.user_id
                    == self.user_id
                )
            ).scalar_one()

            challenge = session.get(
                OTPChallenge,
                credential.otp_challenge_id
            )

            consumed_at = now - timedelta(minutes=11)

            challenge.created_at = (
                consumed_at - timedelta(minutes=1)
            )

            challenge.expires_at = (
                challenge.created_at
                + timedelta(minutes=5)
            )

            challenge.consumed_at = consumed_at

            credential.created_at = consumed_at

            credential.expires_at = (
                consumed_at + timedelta(minutes=10)
            )

        with self.assertRaises(InvalidPasswordResetToken):

            self.reset(token)

        self.assertIsNone(
            self.get_credential().consumed_at
        )

        self.assertTrue(
            self.get_user().password_hash
            == self.old_hash
        )

    # ======================================
    # 9. INVALIDATED RESET TOKEN
    # ======================================

    def test_invalidated_reset_token_rejected(self):

        token = self.issue_reset_token()

        with self.database.transaction() as session:

            credential = session.execute(
                select(PasswordResetCredential).where(
                    PasswordResetCredential.user_id
                    == self.user_id
                )
            ).scalar_one()

            credential.invalidated_at = (
                self.database_time(session)
            )

        with self.assertRaises(InvalidPasswordResetToken):

            self.reset(token)

        self.assertTrue(
            self.get_user().password_hash
            == self.old_hash
        )

        self.assertIsNone(
            self.get_credential().consumed_at
        )

    # ======================================
    # 10. CONCURRENT SINGLE-USE RESET
    # ======================================

    def test_concurrent_reset_single_use(self):

        token = self.issue_reset_token()

        barrier = Barrier(2)

        passwords = [
            secrets.token_urlsafe(32),
            secrets.token_urlsafe(32)
        ]

        def worker(password):

            barrier.wait(timeout=30)

            try:

                self.reset(
                    token,
                    password=password
                )

                return "success", password

            except InvalidPasswordResetToken:

                return "rejected", password

        with ThreadPoolExecutor(max_workers=2) as executor:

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

        self.assertIsNotNone(
            self.get_credential().consumed_at
        )

        print("\nConcurrent reset requests: 2")
        print("Successful password resets: 1")
        print("Rejected password resets: 1")

    # ======================================
    # 11. ATOMIC TRANSACTION ROLLBACK
    # ======================================

    def test_failed_reset_rolls_back_all_changes(self):

        existing_session = self.login()

        token = self.issue_reset_token()

        original_revoke = self.service._revoke_sessions

        def simulate_failure(session, user_id, now):

            # Execute the real database revocation
            # before simulating transaction failure.

            original_revoke(
                session,
                user_id,
                now
            )

            raise RuntimeError(
                "SYNTHETIC_PASSWORD_RESET_FAILURE"
            )

        with patch.object(
            self.service,
            "_revoke_sessions",
            side_effect=simulate_failure
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                "SYNTHETIC_PASSWORD_RESET_FAILURE"
            ):

                self.reset(token)

        # Password replacement and token consumption
        # must both have rolled back.

        self.assertTrue(
            self.get_user().password_hash
            == self.old_hash
        )

        self.assertIsNone(
            self.get_credential().consumed_at
        )

        # The previous access session must still work.

        principal = self.access.authenticate(
            existing_session.access_token
        )

        self.assertEqual(
            principal.user_id,
            self.user_id
        )

        # Retrying the original token must succeed.

        result = self.reset(token)

        self.assertEqual(
            result.revoked_session_count,
            1
        )

        self.assert_session_revoked(
            existing_session
        )

        print("\nPassword reset failure: SIMULATED")
        print("Original password preservation: VERIFIED")
        print("Reset credential rollback: VERIFIED")
        print("Session revocation rollback: VERIFIED")
        print("Password reset retry: VERIFIED")

    # ======================================
    # 12. INVALID TOKEN PURPOSE PROTECTION
    # ======================================

    def test_invalid_and_wrong_purpose_tokens(self):

        credentials = self.login()

        token = self.issue_reset_token()

        for invalid_token in (
            "",
            "invalid-token",
            None,
            self.tokens.generate_token(),
            credentials.access_token,
            credentials.refresh_token
        ):

            with self.assertRaises(
                InvalidPasswordResetToken
            ):

                self.reset(invalid_token)

        self.assertIsNone(
            self.get_credential().consumed_at
        )

        self.assertTrue(
            self.get_user().password_hash
            == self.old_hash
        )

        # The original reset token still works.

        self.reset(token)

    # ======================================
    # 13. PERSISTENT RESET RATE LIMITING
    # ======================================

    def test_reset_ip_quota_enforced(self):

        token = self.issue_reset_token()

        # Requesting the recovery OTP has already
        # reserved one password_reset_ip request.

        request = RateLimitRequest(
            "password_reset_ip",
            self.ip
        )

        for _ in range(9):

            self.assertTrue(
                self.rate_limiter.reserve(
                    [request]
                ).allowed
            )

        with self.assertRaises(
            PasswordResetRateLimitError
        ):

            self.reset(token)

        self.assertIsNone(
            self.get_credential().consumed_at
        )

        self.assertTrue(
            self.get_user().password_hash
            == self.old_hash
        )

        print("\nPersistent reset IP quota: VERIFIED")


# ==========================================
# 14. RUN LIVE TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - LIVE PASSWORD RESET TESTS")
    print("=" * 65, flush=True)

    test_run = unittest.main(
        verbosity=2,
        exit=False
    )

    if not test_run.result.wasSuccessful():

        raise SystemExit(1)

    print("\n" + "=" * 65)
    print("FINAL PASSWORD RESET TEST SUMMARY")
    print("=" * 65)

    print("Tests Passed:", test_run.result.testsRun)
    print("Tests Failed: 0")
    print("Database: PostgreSQL")
    print("Complete password recovery: VERIFIED")
    print("Old password rejection: VERIFIED")
    print("New password authentication: VERIFIED")
    print("Reset credential consumption: VERIFIED")
    print("Reset token reuse protection: VERIFIED")
    print("Expired token rejection: VERIFIED")
    print("Invalidated token rejection: VERIFIED")
    print("Outstanding OTP invalidation: VERIFIED")
    print("Existing session revocation: VERIFIED")
    print("Independent account isolation: VERIFIED")
    print("Concurrent password reset protection: VERIFIED")
    print("Atomic transaction rollback: VERIFIED")
    print("Token purpose isolation: VERIFIED")
    print("Persistent rate limiting: VERIFIED")
    print("Synthetic database cleanup: VERIFIED")
    print("Real emails sent: 0")
    print("Live Password Reset Tests: PASSED")
    print("=" * 65)