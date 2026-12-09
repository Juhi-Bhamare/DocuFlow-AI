# DOCUFLOW AI - LIVE OTP CHALLENGE REPOSITORY TESTS

import unittest

from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select, text, func

from backend.app.db.model_registry import (
    User,
    PendingRegistration,
    OTPChallenge
)

from backend.app.db.repositories.otp_challenge_repository import (
    OTPChallengeRepository,
    OTPRepositoryError
)

from backend.app.services.database_connection import (
    DatabaseConnection
)


EXPECTED_REVISION = "d84e7b9a21c3"


# ==========================================
# 1. LIVE REPOSITORY TEST SUITE
# ==========================================

class LiveOTPRepositoryTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):

        cls.database = DatabaseConnection()

        cls.addClassCleanup(
            cls.database.dispose
        )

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
    # 2. SYNTHETIC TEST ENVIRONMENT
    # ======================================

    def setUp(self):

        self.session = (
            self.database.session_factory()
        )

        self.transaction = self.session.begin()

        self.registration_ids = []
        self.user_ids = []
        self.challenge_ids = []

        self.addCleanup(
            self.rollback_and_verify
        )

        self.now = self.session.execute(
            text("SELECT clock_timestamp()")
        ).scalar_one()

        self.registration = (
            self.create_registration()
        )

        self.repository = OTPChallengeRepository(
            self.session,
            pending_registration_id=(
                self.registration.id
            )
        )

        self.repository.lock_owner()

    # ======================================
    # 3. CREATE SYNTHETIC REGISTRATION
    # ======================================

    def create_registration(self):

        registration_id = uuid4()

        self.registration_ids.append(
            registration_id
        )

        registration = PendingRegistration(
            id=registration_id,
            registration_token_hash=(
                uuid4().hex + uuid4().hex
            ),
            full_name="Synthetic Test User",
            email=(
                f"otp-test-{registration_id.hex}"
                "@example.com"
            ),
            phone_number="+918123456789",
            created_at=(
                self.now - timedelta(minutes=1)
            ),
            expires_at=(
                self.now + timedelta(minutes=29)
            )
        )

        self.session.add(registration)
        self.session.flush()

        return registration

    # ======================================
    # 4. CREATE SYNTHETIC OTP CHALLENGE
    # ======================================

    def create_challenge(
        self,
        repository=None,
        channel="email",
        created_at=None,
        expires_at=None
    ):

        if repository is None:

            repository = self.repository

        if created_at is None:

            created_at = (
                self.now - timedelta(seconds=30)
            )

        if expires_at is None:

            expires_at = (
                created_at + timedelta(minutes=5)
            )

        challenge_id = uuid4()

        self.challenge_ids.append(
            challenge_id
        )

        return repository.create_challenge(
            challenge_id=challenge_id,
            channel=channel,
            otp_digest="a" * 64,
            created_at=created_at,
            expires_at=expires_at,
            max_attempts=5
        )

    # ======================================
    # 5. SAFE DATABASE CLEANUP
    # ======================================

    def rollback_and_verify(self):

        try:

            self.session.rollback()

        finally:

            self.session.close()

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
                OTPChallenge.id,
                self.challenge_ids
            )
        )

        with self.database.engine.connect() as connection:

            for model, column, identifiers in targets:

                if not identifiers:

                    continue

                remaining = connection.execute(
                    select(func.count())
                    .select_from(model)
                    .where(
                        column.in_(identifiers)
                    )
                ).scalar_one()

                self.assertEqual(
                    remaining,
                    0,
                    "Synthetic test records remain."
                )

    # ======================================
    # 6. CHALLENGE CREATION AND RETRIEVAL
    # ======================================

    def test_create_and_retrieve_challenge(self):

        challenge = self.create_challenge()

        retrieved = (
            self.repository.get_challenge(
                challenge.id,
                "email"
            )
        )

        self.assertIsNotNone(retrieved)

        self.assertEqual(
            retrieved.id,
            challenge.id
        )

        self.assertEqual(
            retrieved.destination,
            self.registration.email
        )

        self.assertEqual(
            retrieved.purpose,
            "registration"
        )

        self.assertEqual(
            retrieved.failed_attempts,
            0
        )

        self.assertEqual(
            retrieved.max_attempts,
            5
        )

        self.assertIsNone(
            retrieved.consumed_at
        )

        self.assertIsNone(
            retrieved.invalidated_at
        )

        latest = self.repository.get_latest(
            "email"
        )

        self.assertEqual(
            latest.id,
            challenge.id
        )

    # ======================================
    # 7. CROSS-OWNER ACCESS PROTECTION
    # ======================================

    def test_cross_owner_challenge_isolation(self):

        challenge = self.create_challenge()

        second_registration = (
            self.create_registration()
        )

        second_repository = (
            OTPChallengeRepository(
                self.session,
                pending_registration_id=(
                    second_registration.id
                )
            )
        )

        second_repository.lock_owner()

        retrieved = (
            second_repository.get_challenge(
                challenge.id,
                "email"
            )
        )

        self.assertIsNone(retrieved)

        self.assertIsNone(
            second_repository.get_latest(
                "email"
            )
        )

    # ======================================
    # 8. EMAIL AND SMS ISOLATION
    # ======================================

    def test_email_and_sms_channel_isolation(self):

        email_challenge = (
            self.create_challenge(
                channel="email"
            )
        )

        sms_challenge = (
            self.create_challenge(
                channel="sms"
            )
        )

        self.assertEqual(
            email_challenge.destination,
            self.registration.email
        )

        self.assertEqual(
            sms_challenge.destination,
            self.registration.phone_number
        )

        self.assertIsNone(
            self.repository.get_challenge(
                email_challenge.id,
                "sms"
            )
        )

        self.assertIsNone(
            self.repository.get_challenge(
                sms_challenge.id,
                "email"
            )
        )

        count = self.repository.invalidate_open(
            "email",
            self.now
        )

        self.assertEqual(count, 1)

        self.session.refresh(email_challenge)
        self.session.refresh(sms_challenge)

        self.assertIsNotNone(
            email_challenge.invalidated_at
        )

        self.assertIsNone(
            sms_challenge.invalidated_at
        )

    # ======================================
    # 9. REPLACE AN EXPIRED CHALLENGE
    # ======================================

    def test_expired_challenge_replacement(self):

        old_challenge = self.create_challenge(
            created_at=(
                self.now - timedelta(seconds=55)
            ),
            expires_at=(
                self.now - timedelta(seconds=5)
            )
        )

        invalidated_count = (
            self.repository.invalidate_open(
                "email",
                self.now
            )
        )

        self.assertEqual(
            invalidated_count,
            1
        )

        self.session.refresh(old_challenge)

        self.assertEqual(
            old_challenge.invalidated_at,
            self.now
        )

        replacement = self.create_challenge(
            created_at=self.now
        )

        latest = self.repository.get_latest(
            "email"
        )

        self.assertEqual(
            latest.id,
            replacement.id
        )

        self.assertNotEqual(
            replacement.id,
            old_challenge.id
        )

        self.assertIsNone(
            replacement.invalidated_at
        )

    # ======================================
    # 10. REPLACE AN EXHAUSTED CHALLENGE
    # ======================================

    def test_exhausted_challenge_replacement(self):

        challenge = self.create_challenge()

        challenge.failed_attempts = 5

        self.session.flush()

        invalidated_count = (
            self.repository.invalidate_open(
                "email",
                self.now
            )
        )

        self.assertEqual(
            invalidated_count,
            1
        )

        self.session.refresh(challenge)

        self.assertEqual(
            challenge.failed_attempts,
            5
        )

        self.assertIsNotNone(
            challenge.invalidated_at
        )

        replacement = self.create_challenge(
            created_at=self.now
        )

        self.assertEqual(
            replacement.failed_attempts,
            0
        )

        self.assertIsNone(
            replacement.invalidated_at
        )

    # ======================================
    # 11. PRESERVE CONSUMED CHALLENGES
    # ======================================

    def test_consumed_challenge_preserved(self):

        challenge = self.create_challenge()

        challenge.consumed_at = self.now

        self.session.flush()

        invalidated_count = (
            self.repository.invalidate_open(
                "email",
                self.now
            )
        )

        self.assertEqual(
            invalidated_count,
            0
        )

        self.session.refresh(challenge)

        self.assertEqual(
            challenge.consumed_at,
            self.now
        )

        self.assertIsNone(
            challenge.invalidated_at
        )

    # ======================================
    # 12. PASSWORD RECOVERY CHALLENGES
    # ======================================

    def test_password_recovery_challenge(self):

        user_id = uuid4()

        self.user_ids.append(user_id)

        user = User(
            id=user_id,
            email=(
                f"recovery-test-{user_id.hex}"
                "@example.com"
            )
        )

        self.session.add(user)
        self.session.flush()

        repository = OTPChallengeRepository(
            self.session,
            user_id=user_id
        )

        repository.lock_owner()

        challenge = self.create_challenge(
            repository=repository,
            channel="email"
        )

        self.assertEqual(
            challenge.user_id,
            user_id
        )

        self.assertIsNone(
            challenge.pending_registration_id
        )

        self.assertEqual(
            challenge.purpose,
            "password_reset"
        )

        self.assertEqual(
            challenge.destination,
            user.email
        )

        with self.assertRaises(
            OTPRepositoryError
        ):

            repository.get_latest("sms")


# ==========================================
# 13. RUN LIVE TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - LIVE OTP REPOSITORY TESTS")
    print("=" * 65, flush=True)

    test_run = unittest.main(
        verbosity=2,
        exit=False
    )

    if not test_run.result.wasSuccessful():

        raise SystemExit(1)

    print("\n" + "=" * 65)
    print("FINAL OTP REPOSITORY TEST SUMMARY")
    print("=" * 65)

    print(
        "Tests Passed:",
        test_run.result.testsRun
    )

    print("Tests Failed: 0")
    print("Database: PostgreSQL")
    print("Challenge creation: VERIFIED")
    print("Owner isolation: VERIFIED")
    print("Channel isolation: VERIFIED")
    print("Challenge replacement: VERIFIED")
    print("Consumed challenge preservation: VERIFIED")
    print("Password recovery repository: VERIFIED")
    print("Synthetic record cleanup: VERIFIED")
    print("Real emails sent: 0")
    print("Real SMS messages sent: 0")
    print("Live OTP Repository Tests: PASSED")
    print("=" * 65)