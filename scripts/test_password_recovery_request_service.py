# DOCUFLOW AI - LIVE PASSWORD RECOVERY REQUEST TESTS

import secrets
import unittest

from uuid import uuid4
from unittest.mock import MagicMock

from pydantic import SecretStr
from sqlalchemy import select, delete, func, text, tuple_

from backend.app.db.model_registry import (
    User,
    OTPChallenge,
    AuthRateLimit
)

from backend.app.services.database_connection import DatabaseConnection
from backend.app.services.auth_config import AuthSettings
from backend.app.services.password_service import PasswordService

from backend.app.services.rate_limit_service import (
    RateLimitService,
    RateLimitRequest
)

from backend.app.services.otp_challenge_service import OTPChallengeService

from backend.app.services.email_delivery_config import (
    load_email_delivery_settings
)

from backend.app.services.email_delivery_service import (
    EmailDeliveryService,
    EmailDeliveryError
)

from backend.app.services.password_recovery_request_service import (
    PasswordRecoveryRequestService,
    PasswordRecoveryRateLimitError,
    RECOVERY_MESSAGE
)


EXPECTED_REVISION = "e91c6b8a207f"


class LivePasswordRecoveryRequestTests(unittest.TestCase):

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

        cls.password_hash = PasswordService().hash_password(
            secrets.token_urlsafe(32)
        )

        print("Database identity: VERIFIED")
        print("Migration revision: VERIFIED")

    # ==========================================
    # 2. ISOLATED TEST ENVIRONMENT
    # ==========================================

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

        self.challenge_service = OTPChallengeService(
            self.settings
        )

        self.email_delivery = MagicMock()

        self.service = PasswordRecoveryRequestService(
            database=self.database,
            challenge_service=self.challenge_service,
            rate_limiter=self.rate_limiter,
            email_delivery=self.email_delivery
        )

        self.user_id = uuid4()

        self.email = (
            f"recovery-test-{self.user_id.hex}"
            "@example.com"
        )

        self.unknown_email = (
            f"unknown-{uuid4().hex}@example.com"
        )

        self.ip = "192.0.2.10"

        self.rate_buckets = set()

        self.addCleanup(self.cleanup_records)

        for scope in (
            "password_reset_ip",
            "otp_send_ip"
        ):

            self.track_bucket(scope, self.ip)

        for email in (
            self.email,
            self.unknown_email
        ):

            for scope in (
                "password_reset_email",
                "otp_send_destination"
            ):

                self.track_bucket(scope, email)

        self.track_bucket(
            "otp_send_global",
            "email"
        )

        self.create_test_user()

    # ==========================================
    # 3. CREATE SYNTHETIC VERIFIED ACCOUNT
    # ==========================================

    def create_test_user(self):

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
                number
                for number in candidates
                if number not in used_numbers
            ]

            if not available:

                raise RuntimeError(
                    "No unused synthetic phone numbers."
                )

            now = session.execute(
                text("SELECT clock_timestamp()")
            ).scalar_one()

            session.add(
                User(
                    id=self.user_id,
                    full_name="Synthetic Recovery Test User",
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

    # ==========================================
    # 4. TEST HELPERS
    # ==========================================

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

    def request(self, email=None):

        return self.service.request_recovery(
            email=self.email if email is None else email,
            client_ip=self.ip
        )

    def get_challenges(self):

        with self.database.transaction() as session:

            return session.execute(
                select(OTPChallenge).where(
                    OTPChallenge.user_id == self.user_id
                )
            ).scalars().all()

    # ==========================================
    # 5. SAFE DATABASE CLEANUP
    # ==========================================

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

    # ==========================================
    # 6. REAL LOCAL EMAIL DELIVERY
    # ==========================================

    def test_recovery_email_delivery_after_commit(self):

        settings = load_email_delivery_settings()

        # Prevent accidental external email delivery.

        self.assertEqual(settings.host, "127.0.0.1")
        self.assertEqual(settings.port, 1025)
        self.assertEqual(settings.mode, "local_plaintext")

        self.assertIsNone(settings.username)
        self.assertIsNone(settings.password)

        real_email_service = EmailDeliveryService(
            settings
        )

        def deliver_after_commit(**kwargs):

            # An independent transaction must see
            # the challenge before SMTP delivery.

            challenges = self.get_challenges()

            self.assertEqual(len(challenges), 1)

            challenge = challenges[0]

            self.assertEqual(
                challenge.purpose,
                "password_reset"
            )

            self.assertEqual(
                challenge.channel,
                "email"
            )

            self.assertEqual(
                challenge.destination,
                self.email
            )

            self.assertEqual(
                kwargs["purpose"],
                "password_reset"
            )

            self.assertIsNone(
                challenge.pending_registration_id
            )

            self.assertIsNone(challenge.consumed_at)
            self.assertIsNone(challenge.invalidated_at)

            self.assertTrue(
                self.settings.build_otp_service().verify_code(
                    kwargs["code"],
                    challenge.otp_digest,
                    challenge.id,
                    challenge.destination,
                    challenge.purpose,
                    challenge.channel
                )
            )

            real_email_service.send_otp(**kwargs)

        self.email_delivery.send_otp.side_effect = (
            deliver_after_commit
        )

        response = self.request(
            self.email.upper()
        )

        self.assertEqual(
            response,
            RECOVERY_MESSAGE
        )

        self.email_delivery.send_otp.assert_called_once()

        challenges = self.get_challenges()

        self.assertEqual(len(challenges), 1)

        challenge = challenges[0]

        self.assertEqual(
            challenge.failed_attempts,
            0
        )

        self.assertEqual(
            len(challenge.otp_digest),
            64
        )

        self.assertEqual(
            (
                challenge.expires_at
                - challenge.created_at
            ).total_seconds(),
            300
        )

        self.assertEqual(
            self.counter(
                "password_reset_email",
                self.email
            ),
            1
        )

        print("\nRecovery challenge persistence: VERIFIED")
        print("Local SMTP submission: VERIFIED")
        print("Delivery after database commit: VERIFIED")

    # ==========================================
    # 7. UNKNOWN ACCOUNT PROTECTION
    # ==========================================

    def test_unknown_account_generic_response(self):

        response = self.request(
            self.unknown_email
        )

        self.assertEqual(
            response,
            RECOVERY_MESSAGE
        )

        self.email_delivery.send_otp.assert_not_called()

        self.assertEqual(
            len(self.get_challenges()),
            0
        )

        self.assertEqual(
            self.counter(
                "password_reset_email",
                self.unknown_email
            ),
            1
        )

        self.assertEqual(
            self.counter(
                "password_reset_ip",
                self.ip
            ),
            1
        )

        self.assertEqual(
            self.counter(
                "otp_send_global",
                "email"
            ),
            0
        )

    # ==========================================
    # 8. INACTIVE ACCOUNT PROTECTION
    # ==========================================

    def test_inactive_account_generic_response(self):

        with self.database.transaction() as session:

            user = session.get(
                User,
                self.user_id
            )

            user.is_active = False

        self.assertEqual(
            self.request(),
            RECOVERY_MESSAGE
        )

        self.email_delivery.send_otp.assert_not_called()

        self.assertEqual(
            len(self.get_challenges()),
            0
        )

    # ==========================================
    # 9. INVALID EMAIL PROTECTION
    # ==========================================

    def test_invalid_email_consumes_ip_quota(self):

        response = self.request(
            "invalid-email"
        )

        self.assertEqual(
            response,
            RECOVERY_MESSAGE
        )

        self.assertEqual(
            self.counter(
                "password_reset_ip",
                self.ip
            ),
            1
        )

        self.assertEqual(
            self.counter(
                "otp_send_ip",
                self.ip
            ),
            1
        )

        self.email_delivery.send_otp.assert_not_called()

        self.assertEqual(
            len(self.get_challenges()),
            0
        )

    # ==========================================
    # 10. RECOVERY RESEND COOLDOWN
    # ==========================================

    def test_recovery_resend_cooldown(self):

        first_response = self.request()

        original = self.get_challenges()[0]

        second_response = self.request()

        self.assertEqual(
            first_response,
            RECOVERY_MESSAGE
        )

        self.assertEqual(
            second_response,
            RECOVERY_MESSAGE
        )

        self.email_delivery.send_otp.assert_called_once()

        challenges = self.get_challenges()

        self.assertEqual(len(challenges), 1)

        self.assertEqual(
            challenges[0].id,
            original.id
        )

        self.assertIsNone(
            challenges[0].invalidated_at
        )

        self.assertEqual(
            self.counter(
                "password_reset_email",
                self.email
            ),
            2
        )

        print("\nRecovery resend cooldown: VERIFIED")

    # ==========================================
    # 11. PERSISTENT DESTINATION RATE LIMIT
    # ==========================================

    def test_email_quota_blocks_recovery(self):

        request = RateLimitRequest(
            "password_reset_email",
            self.email
        )

        for _ in range(3):

            decision = self.rate_limiter.reserve(
                [request]
            )

            self.assertTrue(decision.allowed)

        response = self.request()

        self.assertEqual(
            response,
            RECOVERY_MESSAGE
        )

        self.assertEqual(
            self.counter(
                "password_reset_email",
                self.email
            ),
            3
        )

        self.assertEqual(
            self.counter(
                "password_reset_ip",
                self.ip
            ),
            1
        )

        self.email_delivery.send_otp.assert_not_called()

        self.assertEqual(
            len(self.get_challenges()),
            0
        )

    # ==========================================
    # 12. PERSISTENT IP RATE LIMIT
    # ==========================================

    def test_ip_quota_blocks_recovery(self):

        request = RateLimitRequest(
            "password_reset_ip",
            self.ip
        )

        for _ in range(10):

            decision = self.rate_limiter.reserve(
                [request]
            )

            self.assertTrue(decision.allowed)

        with self.assertRaises(
            PasswordRecoveryRateLimitError
        ) as captured:

            self.request()

        self.assertGreater(
            captured.exception.retry_after_seconds,
            0
        )

        self.assertEqual(
            self.counter(
                "password_reset_ip",
                self.ip
            ),
            10
        )

        self.assertEqual(
            self.counter(
                "password_reset_email",
                self.email
            ),
            0
        )

        self.email_delivery.send_otp.assert_not_called()

        self.assertEqual(
            len(self.get_challenges()),
            0
        )

    # ==========================================
    # 13. FAILED DELIVERY COMPENSATION
    # ==========================================

    def test_failed_delivery_invalidates_challenge(self):

        self.email_delivery.send_otp.side_effect = (
            EmailDeliveryError(
                "SYNTHETIC_PROVIDER_FAILURE"
            )
        )

        response = self.request()

        self.assertEqual(
            response,
            RECOVERY_MESSAGE
        )

        challenges = self.get_challenges()

        self.assertEqual(len(challenges), 1)

        challenge = challenges[0]

        self.assertIsNotNone(
            challenge.invalidated_at
        )

        self.assertIsNone(
            challenge.consumed_at
        )

        self.assertEqual(
            challenge.failed_attempts,
            0
        )

        # Requesting recovery must never change
        # an existing password.

        with self.database.transaction() as session:

            user = session.get(
                User,
                self.user_id
            )

            self.assertTrue(
                user.password_hash == self.password_hash
            )

            self.assertTrue(user.is_active)

        print("\nFailed recovery delivery: HANDLED")
        print("Undelivered OTP: INVALIDATED")
        print("Existing password: PRESERVED")


# ==========================================
# 14. RUN LIVE TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - LIVE PASSWORD RECOVERY REQUEST TESTS")
    print("=" * 65, flush=True)

    test_run = unittest.main(
        verbosity=2,
        exit=False
    )

    if not test_run.result.wasSuccessful():

        raise SystemExit(1)

    print("\n" + "=" * 65)
    print("FINAL PASSWORD RECOVERY REQUEST TEST SUMMARY")
    print("=" * 65)

    print("Tests Passed:", test_run.result.testsRun)
    print("Tests Failed: 0")
    print("Database: PostgreSQL")
    print("Recovery challenge persistence: VERIFIED")
    print("Local SMTP submission: VERIFIED")
    print("Delivery after commit: VERIFIED")
    print("Unknown account generic response: VERIFIED")
    print("Inactive account protection: VERIFIED")
    print("Invalid email handling: VERIFIED")
    print("Recovery resend cooldown: VERIFIED")
    print("Persistent email rate limiting: VERIFIED")
    print("Persistent IP rate limiting: VERIFIED")
    print("Failed delivery invalidation: VERIFIED")
    print("Existing password preservation: VERIFIED")
    print("Synthetic database cleanup: VERIFIED")
    print("External emails sent: 0")
    print("Live Password Recovery Request Tests: PASSED")
    print("=" * 65)