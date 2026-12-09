# DOCUFLOW AI - LIVE TRANSACTIONAL OTP SERVICE TESTS

import secrets
import unittest

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

from pydantic import SecretStr

from sqlalchemy import select, delete, func, text

from backend.app.db.model_registry import (
    User,
    PendingRegistration,
    OTPChallenge
)

from backend.app.services.database_connection import (
    DatabaseConnection
)

from backend.app.services.auth_config import AuthSettings

from backend.app.services.password_service import PasswordService

from backend.app.services.otp_challenge_service import (
    OTPChallengeService,
    OTPEligibilityError,
    OTPResendCooldownError
)

from backend.app.services.otp_lifecycle_policy import (
    OTPVerificationStatus
)


EXPECTED_REVISION = "e91c6b8a207f"


class LiveOTPChallengeServiceTests(unittest.TestCase):

    # ==========================================
    # 1. DATABASE SAFETY VERIFICATION
    # ==========================================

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

    # ==========================================
    # 2. SYNTHETIC TEST CONFIGURATION
    # ==========================================

    def setUp(self):

        self.settings = AuthSettings(
            otp_secret_key=SecretStr(
                secrets.token_hex(32)
            )
        )

        self.service = OTPChallengeService(
            self.settings
        )

        self.registration_ids = []
        self.user_ids = []

        self.addCleanup(self.cleanup_records)

        self.registration_id = (
            self.create_registration()
        )

    def database_time(self, session):

        return session.execute(
            text("SELECT clock_timestamp()")
        ).scalar_one()

    # ==========================================
    # 3. CREATE TEST REGISTRATION
    # ==========================================

    def create_registration(self):

        registration_id = uuid4()

        self.registration_ids.append(
            registration_id
        )

        with self.database.transaction() as session:

            now = self.database_time(session)

            registration = PendingRegistration(
                id=registration_id,
                registration_token_hash=(
                    secrets.token_hex(32)
                ),
                full_name="Synthetic OTP Test User",
                email=(
                    f"otp-live-{registration_id.hex}"
                    "@example.com"
                ),
                phone_number="+918123456789",
                created_at=(
                    now - timedelta(minutes=2)
                ),
                expires_at=(
                    now + timedelta(minutes=28)
                )
            )

            session.add(registration)

        return registration_id

    # ==========================================
    # 4. CREATE TEST RECOVERY ACCOUNT
    # ==========================================

    def create_recovery_account(self):

        user_id = uuid4()

        self.user_ids.append(user_id)

        password_hash = PasswordService().hash_password(
            secrets.token_urlsafe(32)
        )

        with self.database.transaction() as session:

            now = self.database_time(session)

            user = User(
                id=user_id,
                full_name="Synthetic Recovery User",
                email=(
                    f"recovery-live-{user_id.hex}"
                    "@example.com"
                ),
                phone_number="+12025550101",
                password_hash=password_hash,
                email_verified_at=now,
                phone_verified_at=now,
                is_active=True
            )

            session.add(user)

        return user_id

    # ==========================================
    # 5. TRANSACTIONAL TEST HELPERS
    # ==========================================

    def issue(self, channel="email"):

        with self.database.transaction() as session:

            return self.service.issue(
                session,
                channel=channel,
                pending_registration_id=(
                    self.registration_id
                )
            )

    def verify(
        self,
        issued,
        code,
        registration_id=None
    ):

        if registration_id is None:
            registration_id = self.registration_id

        with self.database.transaction() as session:

            return self.service.verify(
                session,
                challenge_id=issued.challenge_id,
                channel=issued.channel,
                code=code,
                pending_registration_id=registration_id
            )

    def get_challenge(self, challenge_id):

        with self.database.transaction() as session:

            challenge = session.get(
                OTPChallenge,
                challenge_id
            )

            self.assertIsNotNone(challenge)

            return challenge

    def get_registration(self):

        with self.database.transaction() as session:

            registration = session.get(
                PendingRegistration,
                self.registration_id
            )

            self.assertIsNotNone(registration)

            return registration

    # ==========================================
    # 6. SAFE CLEANUP
    # ==========================================

    def cleanup_records(self):

        with self.database.transaction() as session:

            if self.registration_ids:

                session.execute(
                    delete(PendingRegistration).where(
                        PendingRegistration.id.in_(
                            self.registration_ids
                        )
                    )
                )

            if self.user_ids:

                session.execute(
                    delete(User).where(
                        User.id.in_(self.user_ids)
                    )
                )

        # Independently verify that synthetic
        # owners and their challenges are gone.

        targets = (
            (
                PendingRegistration,
                PendingRegistration.id,
                self.registration_ids
            ),
            (
                User,
                User.id,
                self.user_ids
            ),
            (
                OTPChallenge,
                OTPChallenge.pending_registration_id,
                self.registration_ids
            ),
            (
                OTPChallenge,
                OTPChallenge.user_id,
                self.user_ids
            )
        )

        with self.database.engine.connect() as connection:

            for model, column, identifiers in targets:

                if not identifiers:
                    continue

                remaining = connection.execute(
                    select(func.count())
                    .select_from(model)
                    .where(column.in_(identifiers))
                ).scalar_one()

                self.assertEqual(
                    remaining,
                    0,
                    "Synthetic test records remain."
                )

    # ==========================================
    # 7. PROTECTED OTP STORAGE
    # ==========================================

    def test_issued_otp_persisted_securely(self):

        issued = self.issue()

        challenge = self.get_challenge(
            issued.challenge_id
        )

        self.assertEqual(len(issued.code), 6)

        self.assertEqual(
            len(challenge.otp_digest),
            64
        )

        self.assertNotEqual(
            challenge.otp_digest,
            issued.code
        )

        self.assertEqual(
            challenge.pending_registration_id,
            self.registration_id
        )

        self.assertEqual(
            challenge.expires_at,
            issued.expires_at
        )

        self.assertEqual(
            challenge.expires_at - challenge.created_at,
            timedelta(minutes=5)
        )

        self.assertEqual(
            challenge.failed_attempts,
            0
        )

        self.assertTrue(
            self.settings.build_otp_service().verify_code(
                issued.code,
                challenge.otp_digest,
                challenge.id,
                challenge.destination,
                challenge.purpose,
                challenge.channel
            )
        )

    # ==========================================
    # 8. FAILED ATTEMPT PERSISTENCE
    # ==========================================

    def test_failed_attempts_and_exhaustion(self):

        issued = self.issue()

        wrong_code = (
            "111111"
            if issued.code == "000000"
            else "000000"
        )

        for attempt in range(1, 6):

            result = self.verify(
                issued,
                wrong_code
            )

            self.assertFalse(result.verified)

            challenge = self.get_challenge(
                issued.challenge_id
            )

            self.assertEqual(
                challenge.failed_attempts,
                attempt
            )

        self.assertEqual(
            result.status,
            OTPVerificationStatus.EXHAUSTED
        )

        result = self.verify(
            issued,
            issued.code
        )

        self.assertFalse(result.verified)

        self.assertEqual(
            result.status,
            OTPVerificationStatus.EXHAUSTED
        )

        self.assertIsNone(
            self.get_challenge(
                issued.challenge_id
            ).consumed_at
        )

        self.assertIsNone(
            self.get_registration().email_verified_at
        )

    # ==========================================
    # 9. EMAIL AND MOBILE VERIFICATION
    # ==========================================

    def test_email_then_mobile_verification(self):

        with self.assertRaises(OTPEligibilityError):

            self.issue(channel="sms")

        email_otp = self.issue(channel="email")

        email_result = self.verify(
            email_otp,
            email_otp.code
        )

        self.assertTrue(email_result.verified)

        registration = self.get_registration()

        self.assertIsNotNone(
            registration.email_verified_at
        )

        self.assertIsNone(
            registration.phone_verified_at
        )

        sms_otp = self.issue(channel="sms")

        sms_result = self.verify(
            sms_otp,
            sms_otp.code
        )

        self.assertTrue(sms_result.verified)

        registration = self.get_registration()

        self.assertIsNotNone(
            registration.phone_verified_at
        )

        self.assertGreaterEqual(
            registration.phone_verified_at,
            registration.email_verified_at
        )

        self.assertIsNotNone(
            self.get_challenge(
                email_otp.challenge_id
            ).consumed_at
        )

        self.assertIsNotNone(
            self.get_challenge(
                sms_otp.challenge_id
            ).consumed_at
        )

        with self.assertRaises(OTPEligibilityError):

            self.verify(
                sms_otp,
                sms_otp.code
            )

    # ==========================================
    # 10. RESEND COOLDOWN AND REPLACEMENT
    # ==========================================

    def test_resend_cooldown_and_invalidation(self):

        original = self.issue()

        with self.assertRaises(
            OTPResendCooldownError
        ) as captured:

            self.issue()

        self.assertGreater(
            captured.exception.retry_after_seconds,
            0
        )

        # Simulate elapsed time without waiting.

        with self.database.transaction() as session:

            now = self.database_time(session)

            challenge = session.get(
                OTPChallenge,
                original.challenge_id
            )

            challenge.created_at = (
                now - timedelta(seconds=61)
            )

            challenge.expires_at = (
                challenge.created_at
                + timedelta(minutes=5)
            )

        replacement = self.issue()

        self.assertNotEqual(
            original.challenge_id,
            replacement.challenge_id
        )

        old_record = self.get_challenge(
            original.challenge_id
        )

        self.assertIsNotNone(
            old_record.invalidated_at
        )

        old_result = self.verify(
            original,
            original.code
        )

        self.assertEqual(
            old_result.status,
            OTPVerificationStatus.INVALIDATED
        )

        new_result = self.verify(
            replacement,
            replacement.code
        )

        self.assertTrue(new_result.verified)

    # ==========================================
    # 11. EXPIRED CHALLENGE REJECTION
    # ==========================================

    def test_expired_challenge_rejected(self):

        issued = self.issue()

        with self.database.transaction() as session:

            now = self.database_time(session)

            challenge = session.get(
                OTPChallenge,
                issued.challenge_id
            )

            challenge.created_at = (
                now - timedelta(seconds=70)
            )

            challenge.expires_at = (
                now - timedelta(seconds=1)
            )

        result = self.verify(
            issued,
            issued.code
        )

        self.assertFalse(result.verified)

        self.assertEqual(
            result.status,
            OTPVerificationStatus.EXPIRED
        )

        self.assertIsNone(
            self.get_challenge(
                issued.challenge_id
            ).consumed_at
        )

    # ==========================================
    # 12. CROSS-REGISTRATION ISOLATION
    # ==========================================

    def test_cross_registration_verification_rejected(self):

        issued = self.issue()

        other_registration_id = (
            self.create_registration()
        )

        result = self.verify(
            issued,
            issued.code,
            registration_id=other_registration_id
        )

        self.assertIsNone(result)

        challenge = self.get_challenge(
            issued.challenge_id
        )

        self.assertEqual(
            challenge.failed_attempts,
            0
        )

        self.assertIsNone(
            challenge.consumed_at
        )

        legitimate_result = self.verify(
            issued,
            issued.code
        )

        self.assertTrue(
            legitimate_result.verified
        )

    # ==========================================
    # 13. CONCURRENT SINGLE-USE VERIFICATION
    # ==========================================

    def test_concurrent_single_use_verification(self):

        issued = self.issue()

        barrier = Barrier(2)

        def worker():

            barrier.wait(timeout=30)

            try:

                result = self.verify(
                    issued,
                    issued.code
                )

                return (
                    result is not None
                    and result.verified
                )

            except OTPEligibilityError:

                # Another request may have already
                # verified the registration email.

                return False

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:

            futures = [
                executor.submit(worker)
                for _ in range(2)
            ]

            results = [
                future.result(timeout=60)
                for future in futures
            ]

        successful = sum(results)
        rejected = len(results) - successful

        self.assertEqual(successful, 1)
        self.assertEqual(rejected, 1)

        challenge = self.get_challenge(
            issued.challenge_id
        )

        registration = self.get_registration()

        self.assertIsNotNone(
            challenge.consumed_at
        )

        self.assertEqual(
            registration.email_verified_at,
            challenge.consumed_at
        )

        print("\nConcurrent verification requests: 2")
        print(f"Successful verifications: {successful}")
        print(f"Rejected verifications: {rejected}")

    # ==========================================
    # 14. PASSWORD RECOVERY OTP CONSUMPTION
    # ==========================================

    def test_password_recovery_single_use(self):

        user_id = self.create_recovery_account()

        with self.database.transaction() as session:

            issued = self.service.issue(
                session,
                channel="email",
                user_id=user_id
            )

        with self.database.transaction() as session:

            result = self.service.verify(
                session,
                challenge_id=issued.challenge_id,
                channel="email",
                code=issued.code,
                user_id=user_id
            )

        self.assertTrue(result.verified)

        challenge = self.get_challenge(
            issued.challenge_id
        )

        self.assertEqual(
            challenge.purpose,
            "password_reset"
        )

        self.assertEqual(
            challenge.user_id,
            user_id
        )

        self.assertIsNotNone(
            challenge.consumed_at
        )

        with self.database.transaction() as session:

            replay = self.service.verify(
                session,
                challenge_id=issued.challenge_id,
                channel="email",
                code=issued.code,
                user_id=user_id
            )

        self.assertFalse(replay.verified)

        self.assertEqual(
            replay.status,
            OTPVerificationStatus.CONSUMED
        )


# ==========================================
# 15. RUN LIVE TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - LIVE OTP SERVICE TESTS")
    print("=" * 65, flush=True)

    test_run = unittest.main(
        verbosity=2,
        exit=False
    )

    if not test_run.result.wasSuccessful():

        raise SystemExit(1)

    print("\n" + "=" * 65)
    print("FINAL OTP SERVICE TEST SUMMARY")
    print("=" * 65)

    print("Tests Passed:", test_run.result.testsRun)
    print("Tests Failed: 0")
    print("Database: PostgreSQL")
    print("Protected OTP storage: VERIFIED")
    print("Failed attempt persistence: VERIFIED")
    print("OTP expiration: VERIFIED")
    print("Resend cooldown: VERIFIED")
    print("Previous OTP invalidation: VERIFIED")
    print("Email and mobile verification: VERIFIED")
    print("Cross-registration isolation: VERIFIED")
    print("Concurrent single-use verification: VERIFIED")
    print("Password recovery OTP consumption: VERIFIED")
    print("Synthetic record cleanup: VERIFIED")
    print("Real emails sent: 0")
    print("Real SMS messages sent: 0")
    print("Live OTP Service Tests: PASSED")
    print("=" * 65)