# DOCUFLOW AI - LIVE REGISTRATION OTP INTEGRATION TESTS

import secrets
import unittest

from datetime import timedelta
from unittest.mock import MagicMock
from uuid import uuid4

from pydantic import SecretStr

from sqlalchemy import (
    select,
    delete,
    func,
    text,
    tuple_
)

from backend.app.db.model_registry import (
    PendingRegistration,
    OTPChallenge,
    AuthRateLimit
)

from backend.app.services.database_connection import (
    DatabaseConnection
)

from backend.app.services.auth_config import AuthSettings

from backend.app.services.token_service import (
    TokenService,
    TokenPurpose
)

from backend.app.services.rate_limit_service import (
    RateLimitService,
    RateLimitRequest
)

from backend.app.services.otp_challenge_service import (
    OTPChallengeService
)

from backend.app.services.otp_lifecycle_policy import (
    OTPVerificationStatus
)

from backend.app.services.email_delivery_config import (
    load_email_delivery_settings
)

from backend.app.services.email_delivery_service import (
    EmailDeliveryService,
    EmailDeliveryError
)

from backend.app.services.sms_delivery_service import (
    LocalSMSDeliveryService
)

from backend.app.services.registration_otp_service import (
    RegistrationOTPService,
    RegistrationOTPUnavailable,
    RegistrationOTPRateLimitError,
    RegistrationOTPDeliveryError
)


EXPECTED_REVISION = "b41f5c618294"


class LiveRegistrationOTPTests(unittest.TestCase):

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

        self.challenge_service = OTPChallengeService(
            self.settings
        )

        # Temporary key prevents tests from
        # consuming actual application quotas.

        self.rate_limiter = RateLimitService(
            database=self.database,
            secret_key=secrets.token_bytes(32)
        )

        self.tokens = TokenService()

        self.email_delivery = MagicMock()

        self.sms_delivery = LocalSMSDeliveryService(
            app_env="test"
        )

        self.service = RegistrationOTPService(
            database=self.database,
            challenge_service=self.challenge_service,
            rate_limiter=self.rate_limiter,
            email_delivery=self.email_delivery,
            sms_delivery=self.sms_delivery
        )

        self.registration_ids = []

        self.rate_buckets = set()

        self.ip_address = "192.0.2.10"

        self.phone_number = "+918123456789"

        self.addCleanup(self.cleanup_records)

        self.track_bucket(
            "otp_send_ip",
            self.ip_address
        )

        self.track_bucket(
            "otp_verify_ip",
            self.ip_address
        )

        for channel in ("email", "sms"):

            self.track_bucket(
                "otp_send_global",
                channel
            )

        self.registration = (
            self.create_registration()
        )

    # ======================================
    # 3. TRACK SYNTHETIC COUNTERS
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
                        func.sum(
                            AuthRateLimit.request_count
                        ),
                        0
                    )
                ).where(
                    AuthRateLimit.scope == scope,
                    AuthRateLimit.subject_hash
                    == subject_hash
                )
            ).scalar_one()

    # ======================================
    # 4. CREATE PENDING REGISTRATION
    # ======================================

    def create_registration(self):

        registration_id = uuid4()

        token = self.tokens.generate_token()

        email = (
            f"otp-integration-{registration_id.hex}"
            "@example.com"
        )

        self.registration_ids.append(
            registration_id
        )

        for scope in (
            "otp_send_destination",
            "otp_verify_destination"
        ):

            self.track_bucket(scope, email)

            self.track_bucket(
                scope,
                self.phone_number
            )

        with self.database.transaction() as session:

            now = session.execute(
                text("SELECT clock_timestamp()")
            ).scalar_one()

            record = PendingRegistration(
                id=registration_id,
                registration_token_hash=(
                    self.tokens.hash_token(
                        token,
                        TokenPurpose.REGISTRATION
                    )
                ),
                full_name="Synthetic Registration User",
                email=email,
                phone_number=self.phone_number,
                created_at=(
                    now - timedelta(minutes=2)
                ),
                expires_at=(
                    now + timedelta(minutes=28)
                )
            )

            session.add(record)

        return {
            "id": registration_id,
            "token": token,
            "email": email
        }

    # ======================================
    # 5. REQUEST AND VERIFY HELPERS
    # ======================================

    def request(self, channel="email", token=None):

        return self.service.request_otp(
            registration_token=(
                self.registration["token"]
                if token is None
                else token
            ),
            channel=channel,
            client_ip=self.ip_address
        )

    def verify(self, issued, code, token=None):

        return self.service.verify_otp(
            registration_token=(
                self.registration["token"]
                if token is None
                else token
            ),
            challenge_id=issued.challenge_id,
            channel=issued.channel,
            code=code,
            client_ip=self.ip_address
        )

    def latest_email_code(self):

        return (
            self.email_delivery.send_otp
            .call_args.kwargs["code"]
        )

    def get_challenge(self, challenge_id):

        with self.database.transaction() as session:

            record = session.get(
                OTPChallenge,
                challenge_id
            )

            self.assertIsNotNone(record)

            return record

    def get_registration(self):

        with self.database.transaction() as session:

            return session.get(
                PendingRegistration,
                self.registration["id"]
            )

    def simulate_cooldown_elapsed(self, challenge_id):

        with self.database.transaction() as session:

            now = session.execute(
                text("SELECT clock_timestamp()")
            ).scalar_one()

            record = session.get(
                OTPChallenge,
                challenge_id
            )

            record.created_at = (
                now - timedelta(seconds=61)
            )

            record.expires_at = (
                record.created_at
                + timedelta(minutes=5)
            )

    # ======================================
    # 6. SAFE TEST CLEANUP
    # ======================================

    def cleanup_records(self):

        counter_condition = tuple_(
            AuthRateLimit.scope,
            AuthRateLimit.subject_hash
        ).in_(sorted(self.rate_buckets))

        with self.database.transaction() as session:

            session.execute(
                delete(PendingRegistration).where(
                    PendingRegistration.id.in_(
                        self.registration_ids
                    )
                )
            )

            session.execute(
                delete(AuthRateLimit).where(
                    counter_condition
                )
            )

        self.sms_delivery.drain_messages()

        # Verify cleanup independently.

        with self.database.engine.connect() as connection:

            registration_count = connection.execute(
                select(func.count())
                .select_from(PendingRegistration)
                .where(
                    PendingRegistration.id.in_(
                        self.registration_ids
                    )
                )
            ).scalar_one()

            challenge_count = connection.execute(
                select(func.count())
                .select_from(OTPChallenge)
                .where(
                    OTPChallenge.pending_registration_id.in_(
                        self.registration_ids
                    )
                )
            ).scalar_one()

            counter_count = connection.execute(
                select(func.count())
                .select_from(AuthRateLimit)
                .where(counter_condition)
            ).scalar_one()

            self.assertEqual(registration_count, 0)
            self.assertEqual(challenge_count, 0)
            self.assertEqual(counter_count, 0)

    # ======================================
    # 7. COMPLETE EMAIL AND SMS WORKFLOW
    # ======================================

    def test_complete_verification_workflow(self):

        settings = load_email_delivery_settings()

        # Never use an external SMTP provider
        # during automated integration tests.

        self.assertEqual(settings.host, "127.0.0.1")
        self.assertEqual(settings.port, 1025)

        self.assertEqual(
            settings.mode,
            "local_plaintext"
        )

        self.assertIsNone(settings.username)
        self.assertIsNone(settings.password)

        real_email_service = EmailDeliveryService(
            settings
        )

        def deliver_after_commit(**kwargs):

            # A separate database connection must
            # see the OTP before SMTP submission.

            with self.database.transaction() as session:

                challenge = session.execute(
                    select(OTPChallenge).where(
                        OTPChallenge.pending_registration_id
                        == self.registration["id"],
                        OTPChallenge.channel == "email"
                    )
                ).scalar_one()

                self.assertEqual(
                    challenge.destination,
                    kwargs["recipient"]
                )

                self.assertTrue(
                    self.settings.build_otp_service()
                    .verify_code(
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

        email_issued = self.request("email")

        self.assertFalse(
            hasattr(email_issued, "code")
        )

        self.assertFalse(
            hasattr(email_issued, "otp_digest")
        )

        email_code = self.latest_email_code()

        wrong_code = (
            "111111"
            if email_code == "000000"
            else "000000"
        )

        incorrect = self.verify(
            email_issued,
            wrong_code
        )

        self.assertFalse(incorrect.verified)

        self.assertEqual(
            self.get_challenge(
                email_issued.challenge_id
            ).failed_attempts,
            1
        )

        correct = self.verify(
            email_issued,
            email_code
        )

        self.assertTrue(correct.verified)

        self.assertIsNotNone(
            self.get_registration().email_verified_at
        )

        sms_issued = self.request("sms")

        messages = self.sms_delivery.drain_messages()

        self.assertEqual(len(messages), 1)

        self.assertEqual(
            messages[0].recipient,
            self.phone_number
        )

        sms_code = messages[0].body.split(
            "Your verification code is ",
            1
        )[1][:6]

        sms_result = self.verify(
            sms_issued,
            sms_code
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

        self.assertEqual(
            self.counter(
                "otp_verify_destination",
                self.registration["email"]
            ),
            2
        )

        print("\nLocal SMTP submission: VERIFIED")

        print("Simulated SMS delivery: VERIFIED")

        print("Both contact verifications: VERIFIED")

    # ======================================
    # 8. INVALID TOKEN PROTECTION
    # ======================================

    def test_invalid_token_consumes_ip_quota(self):

        with self.assertRaises(
            RegistrationOTPUnavailable
        ):

            self.request(
                token="invalid-token"
            )

        self.assertEqual(
            self.counter(
                "otp_send_ip",
                self.ip_address
            ),
            1
        )

        self.email_delivery.send_otp.assert_not_called()

        self.assertEqual(
            self.sms_delivery.message_count(),
            0
        )

    # ======================================
    # 9. DESTINATION RATE LIMITING
    # ======================================

    def test_destination_quota_blocks_delivery(self):

        destination = self.registration["email"]

        request = RateLimitRequest(
            "otp_send_destination",
            destination
        )

        for _ in range(5):

            decision = self.rate_limiter.reserve(
                [request]
            )

            self.assertTrue(decision.allowed)

        with self.assertRaises(
            RegistrationOTPRateLimitError
        ):

            self.request()

        self.assertEqual(
            self.counter(
                "otp_send_destination",
                destination
            ),
            5
        )

        self.assertEqual(
            self.counter(
                "otp_send_ip",
                self.ip_address
            ),
            1
        )

        self.email_delivery.send_otp.assert_not_called()

        with self.database.transaction() as session:

            count = session.execute(
                select(func.count())
                .select_from(OTPChallenge)
                .where(
                    OTPChallenge.pending_registration_id
                    == self.registration["id"]
                )
            ).scalar_one()

            self.assertEqual(count, 0)

    # ======================================
    # 10. DELIVERY FAILURE COMPENSATION
    # ======================================

    def test_delivery_failure_invalidates_otp(self):

        self.email_delivery.send_otp.side_effect = (
            EmailDeliveryError(
                "SYNTHETIC_PROVIDER_FAILURE"
            )
        )

        with self.assertRaises(
            RegistrationOTPDeliveryError
        ) as captured:

            self.request()

        self.assertNotIn(
            "SYNTHETIC_PROVIDER_FAILURE",
            str(captured.exception)
        )

        with self.database.transaction() as session:

            challenge = session.execute(
                select(OTPChallenge).where(
                    OTPChallenge.pending_registration_id
                    == self.registration["id"]
                )
            ).scalar_one()

            self.assertIsNotNone(
                challenge.invalidated_at
            )

            self.assertIsNone(
                challenge.consumed_at
            )

            self.assertIsNone(
                session.get(
                    PendingRegistration,
                    self.registration["id"]
                ).email_verified_at
            )

    # ======================================
    # 11. CROSS-REGISTRATION ISOLATION
    # ======================================

    def test_cross_registration_verification(self):

        issued = self.request()

        code = self.latest_email_code()

        other_registration = (
            self.create_registration()
        )

        with self.assertRaises(
            RegistrationOTPUnavailable
        ):

            self.verify(
                issued,
                code,
                token=other_registration["token"]
            )

        challenge = self.get_challenge(
            issued.challenge_id
        )

        self.assertIsNone(challenge.consumed_at)

        self.assertEqual(
            challenge.failed_attempts,
            0
        )

        legitimate = self.verify(
            issued,
            code
        )

        self.assertTrue(legitimate.verified)

    # ======================================
    # 12. CUMULATIVE VERIFICATION QUOTA
    # ======================================

    def test_resend_does_not_reset_quota(self):

        # Exhaust two challenges, each allowing
        # five incorrect verification attempts.

        for _ in range(2):

            issued = self.request()

            code = self.latest_email_code()

            wrong_code = (
                "111111"
                if code == "000000"
                else "000000"
            )

            for _ in range(5):

                result = self.verify(
                    issued,
                    wrong_code
                )

                self.assertFalse(result.verified)

            self.assertEqual(
                result.status,
                OTPVerificationStatus.EXHAUSTED
            )

            self.simulate_cooldown_elapsed(
                issued.challenge_id
            )

        # A new challenge does not reset the
        # destination's verification quota.

        third = self.request()

        correct_code = self.latest_email_code()

        with self.assertRaises(
            RegistrationOTPRateLimitError
        ):

            self.verify(
                third,
                correct_code
            )

        self.assertEqual(
            self.counter(
                "otp_verify_destination",
                self.registration["email"]
            ),
            10
        )

        self.assertEqual(
            self.counter(
                "otp_verify_ip",
                self.ip_address
            ),
            11
        )

        third_record = self.get_challenge(
            third.challenge_id
        )

        self.assertIsNone(
            third_record.consumed_at
        )

        self.assertEqual(
            third_record.failed_attempts,
            0
        )

        self.assertIsNone(
            self.get_registration().email_verified_at
        )


# ==========================================
# 13. RUN LIVE INTEGRATION TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - LIVE REGISTRATION OTP TESTS")
    print("=" * 65, flush=True)

    test_run = unittest.main(
        verbosity=2,
        exit=False
    )

    if not test_run.result.wasSuccessful():

        raise SystemExit(1)

    print("\n" + "=" * 65)
    print("FINAL REGISTRATION OTP INTEGRATION SUMMARY")
    print("=" * 65)

    print("Tests Passed:", test_run.result.testsRun)
    print("Tests Failed: 0")
    print("Database: PostgreSQL")
    print("Email delivery after commit: VERIFIED")
    print("Local SMTP submission: VERIFIED")
    print("Simulated SMS verification: VERIFIED")
    print("Registration token authorization: VERIFIED")
    print("Persistent rate limiting: VERIFIED")
    print("Failed delivery invalidation: VERIFIED")
    print("Cross-registration isolation: VERIFIED")
    print("Quota persistence across resends: VERIFIED")
    print("Synthetic database cleanup: VERIFIED")
    print("External emails sent: 0")
    print("Real SMS messages sent: 0")
    print("Registration OTP Integration: PASSED")
    print("=" * 65)
