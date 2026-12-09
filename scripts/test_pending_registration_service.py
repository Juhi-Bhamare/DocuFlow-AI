# DOCUFLOW AI - LIVE PENDING REGISTRATION TESTS

import secrets
import unittest

from datetime import timedelta
from unittest.mock import MagicMock
from uuid import uuid4

from pydantic import SecretStr
from sqlalchemy import select, delete, func, text, tuple_

from backend.app.db.model_registry import (
    User,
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
    RateLimitService
)

from backend.app.services.pending_registration_service import (
    PendingRegistrationService,
    RegistrationValidationError,
    RegistrationRateLimitError
)

from backend.app.services.otp_challenge_service import (
    OTPChallengeService
)

from backend.app.services.registration_otp_service import (
    RegistrationOTPService,
    RegistrationOTPUnavailable
)

from backend.app.services.sms_delivery_service import (
    LocalSMSDeliveryService
)


EXPECTED_REVISION = "b41f5c618294"


class LivePendingRegistrationTests(unittest.TestCase):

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
                    "Unexpected database revision."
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

        self.tokens = TokenService()

        self.registration_service = (
            PendingRegistrationService(
                database=self.database,
                settings=self.settings,
                rate_limiter=self.rate_limiter
            )
        )

        self.email_delivery = MagicMock()

        self.sms_delivery = LocalSMSDeliveryService(
            app_env="test"
        )

        self.otp_service = RegistrationOTPService(
            database=self.database,
            challenge_service=OTPChallengeService(
                self.settings
            ),
            rate_limiter=self.rate_limiter,
            email_delivery=self.email_delivery,
            sms_delivery=self.sms_delivery
        )

        self.email = (
            f"registration-test-{uuid4().hex}"
            "@example.com"
        )

        self.phone = "+918123456789"
        self.ip = "192.0.2.10"

        self.registration_ids = []
        self.user_ids = []
        self.rate_buckets = set()

        self.addCleanup(self.cleanup_records)

        for scope in (
            "registration_ip",
            "otp_send_ip",
            "otp_verify_ip"
        ):

            self.track_bucket(scope, self.ip)

        self.track_bucket(
            "registration_phone",
            self.phone
        )

        for channel in ("email", "sms"):

            self.track_bucket(
                "otp_send_global",
                channel
            )

        for scope in (
            "otp_send_destination",
            "otp_verify_destination"
        ):

            self.track_bucket(scope, self.phone)

    # ==========================================
    # 3. TEST HELPERS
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

    def register(self, email=None, **overrides):

        email = self.email if email is None else email

        for scope in (
            "registration_email",
            "otp_send_destination",
            "otp_verify_destination"
        ):

            self.track_bucket(scope, email)

        arguments = {
            "full_name": "  Synthetic   Test User  ",
            "email": email,
            "phone_number": "+91 81234 56789",
            "client_ip": self.ip
        }

        arguments.update(overrides)

        result = self.registration_service.start_registration(
            **arguments
        )

        self.registration_ids.append(
            result.registration_id
        )

        return result

    def get_registration(self, registration_id):

        with self.database.transaction() as session:

            record = session.get(
                PendingRegistration,
                registration_id
            )

            self.assertIsNotNone(record)

            return record

    # ==========================================
    # 4. SAFE TEST CLEANUP
    # ==========================================

    def cleanup_records(self):

        counter_condition = tuple_(
            AuthRateLimit.scope,
            AuthRateLimit.subject_hash
        ).in_(sorted(self.rate_buckets))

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

            session.execute(
                delete(AuthRateLimit).where(
                    counter_condition
                )
            )

        self.sms_delivery.drain_messages()

        targets = (
            (
                PendingRegistration,
                PendingRegistration.id.in_(
                    self.registration_ids
                )
            ),
            (
                OTPChallenge,
                OTPChallenge.pending_registration_id.in_(
                    self.registration_ids
                )
            ),
            (
                User,
                User.id.in_(self.user_ids)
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
    # 5. REGISTRATION PERSISTENCE
    # ==========================================

    def test_pending_registration_persistence(self):

        result = self.register(
            email=self.email.upper()
        )

        record = self.get_registration(
            result.registration_id
        )

        self.assertEqual(
            record.full_name,
            "Synthetic Test User"
        )

        self.assertEqual(record.email, self.email)
        self.assertEqual(record.phone_number, self.phone)

        self.assertIsNone(record.email_verified_at)
        self.assertIsNone(record.phone_verified_at)
        self.assertIsNone(record.consumed_at)

        self.assertEqual(
            record.expires_at - record.created_at,
            timedelta(minutes=30)
        )

        self.assertEqual(
            record.expires_at,
            result.expires_at
        )

        self.assertNotEqual(
            record.registration_token_hash,
            result.registration_token
        )

        self.assertTrue(
            self.tokens.verify_token(
                result.registration_token,
                record.registration_token_hash,
                TokenPurpose.REGISTRATION
            )
        )

        self.assertFalse(
            self.tokens.verify_token(
                result.registration_token,
                record.registration_token_hash,
                TokenPurpose.ACCESS
            )
        )

    # ==========================================
    # 6. COMPLETE OTP INTEGRATION
    # ==========================================

    def test_registration_to_otp_workflow(self):

        registration = self.register()

        token = registration.registration_token

        email_challenge = self.otp_service.request_otp(
            registration_token=token,
            channel="email",
            client_ip=self.ip
        )

        email_code = (
            self.email_delivery.send_otp
            .call_args.kwargs["code"]
        )

        email_result = self.otp_service.verify_otp(
            registration_token=token,
            challenge_id=email_challenge.challenge_id,
            channel="email",
            code=email_code,
            client_ip=self.ip
        )

        self.assertTrue(email_result.verified)

        sms_challenge = self.otp_service.request_otp(
            registration_token=token,
            channel="sms",
            client_ip=self.ip
        )

        messages = self.sms_delivery.drain_messages()

        self.assertEqual(len(messages), 1)

        sms_code = messages[0].body.split(
            "Your verification code is ",
            1
        )[1][:6]

        sms_result = self.otp_service.verify_otp(
            registration_token=token,
            challenge_id=sms_challenge.challenge_id,
            channel="sms",
            code=sms_code,
            client_ip=self.ip
        )

        self.assertTrue(sms_result.verified)

        record = self.get_registration(
            registration.registration_id
        )

        self.assertIsNotNone(record.email_verified_at)
        self.assertIsNotNone(record.phone_verified_at)

        self.assertGreaterEqual(
            record.phone_verified_at,
            record.email_verified_at
        )

        self.assertIsNone(record.consumed_at)

        print("\nRegistration token authorization: VERIFIED")
        print("Email verification workflow: VERIFIED")
        print("Simulated mobile verification: VERIFIED")

    # ==========================================
    # 7. INVALID INPUT PROTECTION
    # ==========================================

    def test_invalid_details_consume_ip_quota(self):

        with self.assertRaises(
            RegistrationValidationError
        ):

            self.register(full_name="")

        self.assertEqual(
            self.counter("registration_ip", self.ip),
            1
        )

        self.assertEqual(
            self.counter("registration_email", self.email),
            0
        )

        self.assertEqual(
            self.counter("registration_phone", self.phone),
            0
        )

        self.assertEqual(self.registration_ids, [])

    # ==========================================
    # 8. PERSISTENT CONTACT QUOTA
    # ==========================================

    def test_phone_quota_across_different_emails(self):

        for _ in range(5):

            email = (
                f"quota-test-{uuid4().hex}@example.com"
            )

            self.register(email=email)

        blocked_email = (
            f"blocked-test-{uuid4().hex}@example.com"
        )

        with self.assertRaises(
            RegistrationRateLimitError
        ):

            self.register(email=blocked_email)

        self.assertEqual(
            self.counter("registration_phone", self.phone),
            5
        )

        self.assertEqual(
            self.counter("registration_ip", self.ip),
            6
        )

        self.assertEqual(
            self.counter(
                "registration_email",
                blocked_email
            ),
            0
        )

        self.assertEqual(
            len(self.registration_ids),
            5
        )

    # ==========================================
    # 9. EXPIRED REGISTRATION TOKEN
    # ==========================================

    def test_expired_registration_token_rejected(self):

        result = self.register()

        # Simulate expiration without waiting
        # for the full registration lifetime.

        with self.database.transaction() as session:

            now = session.execute(
                text("SELECT clock_timestamp()")
            ).scalar_one()

            record = session.get(
                PendingRegistration,
                result.registration_id
            )

            record.created_at = (
                now - timedelta(minutes=31)
            )

            record.expires_at = (
                record.created_at
                + timedelta(minutes=30)
            )

        with self.assertRaises(
            RegistrationOTPUnavailable
        ):

            self.otp_service.request_otp(
                registration_token=result.registration_token,
                channel="email",
                client_ip=self.ip
            )

        self.email_delivery.send_otp.assert_not_called()

        with self.database.transaction() as session:

            count = session.execute(
                select(func.count())
                .select_from(OTPChallenge)
                .where(
                    OTPChallenge.pending_registration_id
                    == result.registration_id
                )
            ).scalar_one()

            self.assertEqual(count, 0)

    # ==========================================
    # 10. EXISTING ACCOUNT PROTECTION
    # ==========================================

    def test_existing_account_is_not_modified(self):

        user_id = uuid4()

        self.user_ids.append(user_id)

        with self.database.transaction() as session:

            session.add(
                User(
                    id=user_id,
                    email=self.email
                )
            )

        # Starting a pending registration must
        # not reveal or overwrite an existing account.

        result = self.register()

        self.assertIsNotNone(result.registration_id)

        with self.database.transaction() as session:

            user = session.get(User, user_id)

            self.assertIsNotNone(user)
            self.assertEqual(user.email, self.email)
            self.assertFalse(user.is_active)
            self.assertIsNone(user.password_hash)
            self.assertIsNone(user.email_verified_at)
            self.assertIsNone(user.phone_verified_at)

            count = session.execute(
                select(func.count())
                .select_from(User)
                .where(User.email == self.email)
            ).scalar_one()

            self.assertEqual(count, 1)


# ==========================================
# 11. RUN LIVE TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - LIVE PENDING REGISTRATION TESTS")
    print("=" * 65, flush=True)

    test_run = unittest.main(
        verbosity=2,
        exit=False
    )

    if not test_run.result.wasSuccessful():

        raise SystemExit(1)

    print("\n" + "=" * 65)
    print("FINAL PENDING REGISTRATION TEST SUMMARY")
    print("=" * 65)

    print("Tests Passed:", test_run.result.testsRun)
    print("Tests Failed: 0")
    print("Database: PostgreSQL")
    print("Registration persistence: VERIFIED")
    print("Protected registration tokens: VERIFIED")
    print("Contact normalization: VERIFIED")
    print("Registration OTP integration: VERIFIED")
    print("Persistent registration quotas: VERIFIED")
    print("Expired registration rejection: VERIFIED")
    print("Existing account preservation: VERIFIED")
    print("Synthetic database cleanup: VERIFIED")
    print("Real emails sent: 0")
    print("Real SMS messages sent: 0")
    print("Live Pending Registration Tests: PASSED")
    print("=" * 65)