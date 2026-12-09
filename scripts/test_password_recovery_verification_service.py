# DOCUFLOW AI - LIVE PASSWORD RECOVERY VERIFICATION TESTS

import secrets
import unittest

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import MagicMock
from uuid import uuid4

from pydantic import SecretStr
from sqlalchemy import select, delete, func, text, tuple_, event
from sqlalchemy.orm import Session

from backend.app.db.model_registry import (
    User,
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
from backend.app.services.token_service import (
    TokenService,
    TokenPurpose
)
from backend.app.services.otp_challenge_service import OTPChallengeService
from backend.app.services.password_recovery_request_service import (
    PasswordRecoveryRequestService,
    RECOVERY_MESSAGE
)
from backend.app.services.password_recovery_verification_service import (
    PasswordRecoveryVerificationService,
    InvalidRecoveryCode,
    RecoveryVerificationRateLimitError
)


EXPECTED_REVISION = "e91c6b8a207f"


class LiveRecoveryVerificationTests(unittest.TestCase):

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

        cls.password_hash = PasswordService().hash_password(
            secrets.token_urlsafe(32)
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

        self.challenges = OTPChallengeService(
            self.settings
        )

        self.email_delivery = MagicMock()
        self.tokens = TokenService()

        self.request_service = PasswordRecoveryRequestService(
            database=self.database,
            challenge_service=self.challenges,
            rate_limiter=self.rate_limiter,
            email_delivery=self.email_delivery
        )

        self.verification_service = (
            PasswordRecoveryVerificationService(
                database=self.database,
                settings=self.settings,
                challenge_service=self.challenges,
                rate_limiter=self.rate_limiter
            )
        )

        self.user_id = uuid4()

        self.email = (
            f"reset-test-{self.user_id.hex}@example.com"
        )

        self.unknown_email = (
            f"unknown-{uuid4().hex}@example.com"
        )

        self.ip = "192.0.2.10"

        self.rate_buckets = set()

        self.addCleanup(self.cleanup_records)

        for scope in (
            "password_reset_ip",
            "otp_send_ip",
            "otp_verify_ip"
        ):
            self.track_bucket(scope, self.ip)

        for email in (self.email, self.unknown_email):

            for scope in (
                "password_reset_email",
                "otp_send_destination",
                "otp_verify_destination"
            ):
                self.track_bucket(scope, email)

        self.track_bucket(
            "otp_send_global",
            "email"
        )

        self.create_user()

    @staticmethod
    def database_time(session):

        return session.execute(
            text("SELECT clock_timestamp()")
        ).scalar_one()

    # ======================================
    # 3. CREATE SYNTHETIC ACCOUNT
    # ======================================

    def create_user(self):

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
                number
                for number in candidates
                if number not in used
            ]

            if not available:
                raise RuntimeError(
                    "No unused synthetic phone numbers."
                )

            now = self.database_time(session)

            session.add(
                User(
                    id=self.user_id,
                    full_name="Synthetic Reset Test User",
                    email=self.email,
                    phone_number=secrets.choice(available),
                    password_hash=self.password_hash,
                    email_verified_at=now,
                    phone_verified_at=now,
                    is_active=True,
                    created_at=now,
                    updated_at=now
                )
            )

    # ======================================
    # 4. RATE LIMIT HELPERS
    # ======================================

    def track_bucket(self, scope, subject):

        subject_hash = self.rate_limiter.hash_subject(
            scope,
            subject
        )

        self.rate_buckets.add(
            (scope, subject_hash)
        )

    def counter(self, scope, subject):

        subject_hash = self.rate_limiter.hash_subject(
            scope,
            subject
        )

        with self.database.engine.connect() as connection:

            return connection.execute(
                select(
                    func.coalesce(
                        func.sum(AuthRateLimit.request_count),
                        0
                    )
                ).where(
                    AuthRateLimit.scope == scope,
                    AuthRateLimit.subject_hash == subject_hash
                )
            ).scalar_one()

    # ======================================
    # 5. RECOVERY TEST HELPERS
    # ======================================

    def request_code(self):

        self.email_delivery.reset_mock()

        response = self.request_service.request_recovery(
            email=self.email,
            client_ip=self.ip
        )

        self.assertEqual(response, RECOVERY_MESSAGE)

        self.email_delivery.send_otp.assert_called_once()

        return (
            self.email_delivery.send_otp
            .call_args.kwargs["code"]
        )

    def verify(self, code, email=None):

        return self.verification_service.verify_recovery(
            email=self.email if email is None else email,
            code=code,
            client_ip=self.ip
        )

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

    def get_credentials(self):

        with self.database.transaction() as session:

            return session.execute(
                select(PasswordResetCredential)
                .where(
                    PasswordResetCredential.user_id
                    == self.user_id
                )
                .order_by(
                    PasswordResetCredential.created_at,
                    PasswordResetCredential.id
                )
            ).scalars().all()

    def assert_password_unchanged(self):

        with self.database.transaction() as session:

            user = session.get(User, self.user_id)

            self.assertTrue(
                user.password_hash == self.password_hash
            )

            self.assertTrue(user.is_active)

    # ======================================
    # 6. SAFE DATABASE CLEANUP
    # ======================================

    def cleanup_records(self):

        counter_condition = tuple_(
            AuthRateLimit.scope,
            AuthRateLimit.subject_hash
        ).in_(sorted(self.rate_buckets))

        with self.database.transaction() as session:

            session.execute(
                delete(User).where(
                    User.id == self.user_id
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
                User.id == self.user_id
            ),
            (
                OTPChallenge,
                OTPChallenge.user_id == self.user_id
            ),
            (
                PasswordResetCredential,
                PasswordResetCredential.user_id
                == self.user_id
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
    # 7. SUCCESSFUL RESET CREDENTIAL
    # ======================================

    def test_successful_reset_credential_issuance(self):

        code = self.request_code()

        result = self.verify(
            code,
            email=self.email.upper()
        )

        challenge = self.get_latest_challenge()
        credentials = self.get_credentials()

        self.assertEqual(len(credentials), 1)

        credential = credentials[0]

        self.assertIsNotNone(challenge.consumed_at)

        self.assertEqual(
            credential.otp_challenge_id,
            challenge.id
        )

        self.assertEqual(
            credential.created_at,
            challenge.consumed_at
        )

        self.assertEqual(
            credential.expires_at - credential.created_at,
            timedelta(minutes=10)
        )

        self.assertEqual(
            credential.expires_at,
            result.expires_at
        )

        self.assertIsNone(credential.consumed_at)
        self.assertIsNone(credential.invalidated_at)

        self.assertTrue(
            credential.token_hash != result.reset_token
        )

        self.assertTrue(
            self.tokens.verify_token(
                result.reset_token,
                credential.token_hash,
                TokenPurpose.PASSWORD_RESET
            )
        )

        self.assertFalse(
            self.tokens.verify_token(
                result.reset_token,
                credential.token_hash,
                TokenPurpose.ACCESS
            )
        )

        self.assertNotIn(
            result.reset_token,
            repr(result)
        )

        self.assert_password_unchanged()

        print("\nOTP consumption: VERIFIED")
        print("Protected reset credential: VERIFIED")
        print("Reset credential lifetime: 10 minutes")
        print("Existing password: UNCHANGED")

    # ======================================
    # 8. OTP REUSE PROTECTION
    # ======================================

    def test_consumed_otp_cannot_be_reused(self):

        code = self.request_code()

        self.verify(code)

        with self.assertRaises(InvalidRecoveryCode):

            self.verify(code)

        self.assertEqual(
            len(self.get_credentials()),
            1
        )

    # ======================================
    # 9. FAILED ATTEMPT PERSISTENCE
    # ======================================

    def test_incorrect_attempts_persist(self):

        code = self.request_code()

        wrong_code = (
            "111111" if code == "000000"
            else "000000"
        )

        for attempt in range(1, 6):

            with self.assertRaises(InvalidRecoveryCode):

                self.verify(wrong_code)

            challenge = self.get_latest_challenge()

            self.assertEqual(
                challenge.failed_attempts,
                attempt
            )

        # Even the correct code cannot be used
        # once the challenge is exhausted.

        with self.assertRaises(InvalidRecoveryCode):

            self.verify(code)

        self.assertIsNone(
            self.get_latest_challenge().consumed_at
        )

        self.assertEqual(
            len(self.get_credentials()),
            0
        )

        self.assert_password_unchanged()

        print("\nPersistent incorrect attempts: VERIFIED")
        print("Exhausted challenge: REJECTED")

    # ======================================
    # 10. EXPIRED OTP PROTECTION
    # ======================================

    def test_expired_otp_rejected(self):

        code = self.request_code()

        challenge_id = self.get_latest_challenge().id

        with self.database.transaction() as session:

            now = self.database_time(session)

            challenge = session.get(
                OTPChallenge,
                challenge_id
            )

            challenge.created_at = (
                now - timedelta(minutes=6)
            )

            challenge.expires_at = (
                challenge.created_at
                + timedelta(minutes=5)
            )

        with self.assertRaises(InvalidRecoveryCode):

            self.verify(code)

        self.assertEqual(
            len(self.get_credentials()),
            0
        )

    # ======================================
    # 11. PREVIOUS RESET TOKEN INVALIDATION
    # ======================================

    def test_new_verification_invalidates_previous_token(self):

        first_code = self.request_code()

        first_result = self.verify(first_code)

        # Move the original challenge and its linked
        # credential timestamps back consistently
        # to simulate the resend cooldown.

        with self.database.transaction() as session:

            now = self.database_time(session)

            challenge = session.execute(
                select(OTPChallenge).where(
                    OTPChallenge.user_id == self.user_id
                )
            ).scalar_one()

            credential = session.execute(
                select(PasswordResetCredential).where(
                    PasswordResetCredential.user_id
                    == self.user_id
                )
            ).scalar_one()

            challenge.created_at = (
                now - timedelta(seconds=65)
            )

            challenge.consumed_at = (
                now - timedelta(seconds=64)
            )

            challenge.expires_at = (
                challenge.created_at
                + timedelta(minutes=5)
            )

            credential.created_at = challenge.consumed_at

            credential.expires_at = (
                credential.created_at
                + timedelta(minutes=10)
            )

        second_code = self.request_code()

        second_result = self.verify(second_code)

        credentials = self.get_credentials()

        self.assertEqual(len(credentials), 2)

        first, second = credentials

        self.assertIsNotNone(first.invalidated_at)
        self.assertIsNone(first.consumed_at)

        self.assertIsNone(second.invalidated_at)
        self.assertIsNone(second.consumed_at)

        self.assertTrue(
            first_result.reset_token
            != second_result.reset_token
        )

        self.assertTrue(
            self.tokens.verify_token(
                second_result.reset_token,
                second.token_hash,
                TokenPurpose.PASSWORD_RESET
            )
        )

        print("\nPrevious reset credential: INVALIDATED")
        print("Replacement reset credential: CREATED")

    # ======================================
    # 12. UNKNOWN ACCOUNT PROTECTION
    # ======================================

    def test_unknown_account_rejected(self):

        code = self.request_code()

        with self.assertRaises(
            InvalidRecoveryCode
        ) as captured:

            self.verify(
                code,
                email=self.unknown_email
            )

        self.assertEqual(
            str(captured.exception),
            "Invalid or expired recovery code."
        )

        self.assertEqual(
            len(self.get_credentials()),
            0
        )

        self.assertIsNone(
            self.get_latest_challenge().consumed_at
        )

        # The legitimate account remains unaffected.

        self.verify(code)

        self.assertEqual(
            len(self.get_credentials()),
            1
        )

    # ======================================
    # 13. INACTIVE ACCOUNT PROTECTION
    # ======================================

    def test_inactive_account_rejected(self):

        code = self.request_code()

        with self.database.transaction() as session:

            user = session.get(User, self.user_id)

            user.is_active = False

        with self.assertRaises(InvalidRecoveryCode):

            self.verify(code)

        self.assertEqual(
            len(self.get_credentials()),
            0
        )

        self.assertIsNone(
            self.get_latest_challenge().consumed_at
        )

    # ======================================
    # 14. CONCURRENT OTP VERIFICATION
    # ======================================

    def test_concurrent_verification_single_use(self):

        code = self.request_code()

        barrier = Barrier(2)

        def worker():

            barrier.wait(timeout=30)

            try:

                self.verify(code)

                return "success"

            except InvalidRecoveryCode:

                return "rejected"

        with ThreadPoolExecutor(max_workers=2) as executor:

            futures = [
                executor.submit(worker)
                for _ in range(2)
            ]

            results = [
                future.result(timeout=60)
                for future in futures
            ]

        self.assertCountEqual(
            results,
            ["success", "rejected"]
        )

        self.assertEqual(
            len(self.get_credentials()),
            1
        )

        self.assertIsNotNone(
            self.get_latest_challenge().consumed_at
        )

        print("\nConcurrent verification requests: 2")
        print("Successful verifications: 1")
        print("Rejected verifications: 1")
        print("Reset credentials created: 1")

    # ======================================
    # 15. PERSISTENT VERIFICATION QUOTA
    # ======================================

    def test_destination_quota_blocks_verification(self):

        code = self.request_code()

        request = RateLimitRequest(
            "otp_verify_destination",
            self.email
        )

        for _ in range(10):

            self.assertTrue(
                self.rate_limiter.reserve(
                    [request]
                ).allowed
            )

        with self.assertRaises(
            RecoveryVerificationRateLimitError
        ):

            self.verify(code)

        self.assertEqual(
            self.counter(
                "otp_verify_destination",
                self.email
            ),
            10
        )

        self.assertEqual(
            self.counter(
                "otp_verify_ip",
                self.ip
            ),
            1
        )

        self.assertEqual(
            len(self.get_credentials()),
            0
        )

        self.assertIsNone(
            self.get_latest_challenge().consumed_at
        )

    # ======================================
    # 16. ATOMIC TRANSACTION ROLLBACK
    # ======================================

    def test_credential_insert_failure_rolls_back_otp(self):

        code = self.request_code()

        failure_triggered = []

        def simulate_failure(
            session,
            flush_context,
            instances
        ):

            for record in session.new:

                if (
                    isinstance(record, PasswordResetCredential)
                    and record.user_id == self.user_id
                ):

                    failure_triggered.append(True)

                    raise RuntimeError(
                        "SYNTHETIC_RESET_CREDENTIAL_FAILURE"
                    )

        event.listen(
            Session,
            "before_flush",
            simulate_failure
        )

        try:

            with self.assertRaisesRegex(
                RuntimeError,
                "SYNTHETIC_RESET_CREDENTIAL_FAILURE"
            ):

                self.verify(code)

        finally:

            event.remove(
                Session,
                "before_flush",
                simulate_failure
            )

        self.assertEqual(len(failure_triggered), 1)

        self.assertIsNone(
            self.get_latest_challenge().consumed_at
        )

        self.assertEqual(
            len(self.get_credentials()),
            0
        )

        # The original OTP remains usable after
        # the unsuccessful transaction rolls back.

        result = self.verify(code)

        self.assertTrue(
            self.tokens.is_valid_token(
                result.reset_token
            )
        )

        self.assertEqual(
            len(self.get_credentials()),
            1
        )

        self.assert_password_unchanged()

        print("\nCredential insertion failure: SIMULATED")
        print("OTP consumption rollback: VERIFIED")
        print("Verification retry: VERIFIED")


# ==========================================
# 17. RUN LIVE TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - LIVE RECOVERY VERIFICATION TESTS")
    print("=" * 65, flush=True)

    test_run = unittest.main(
        verbosity=2,
        exit=False
    )

    if not test_run.result.wasSuccessful():

        raise SystemExit(1)

    print("\n" + "=" * 65)
    print("FINAL RECOVERY VERIFICATION TEST SUMMARY")
    print("=" * 65)

    print("Tests Passed:", test_run.result.testsRun)
    print("Tests Failed: 0")
    print("Database: PostgreSQL")
    print("Recovery OTP verification: VERIFIED")
    print("Protected reset credential storage: VERIFIED")
    print("Reset credential expiration: VERIFIED")
    print("OTP reuse protection: VERIFIED")
    print("Persistent failed attempts: VERIFIED")
    print("Expired OTP rejection: VERIFIED")
    print("Previous credential invalidation: VERIFIED")
    print("Unknown account protection: VERIFIED")
    print("Inactive account protection: VERIFIED")
    print("Concurrent verification protection: VERIFIED")
    print("Persistent verification quotas: VERIFIED")
    print("Atomic credential issuance rollback: VERIFIED")
    print("Existing password preservation: VERIFIED")
    print("Synthetic database cleanup: VERIFIED")
    print("Real emails sent: 0")
    print("Live Recovery Verification Tests: PASSED")
    print("=" * 65)