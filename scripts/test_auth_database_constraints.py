# DOCUFLOW AI - LIVE AUTHENTICATION DATABASE TESTS

import secrets
import unittest

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import insert, update, select
from sqlalchemy.exc import IntegrityError

from backend.app.services.database_connection import (
    DatabaseConnection
)

from backend.app.db.user_model import User
from backend.app.db.auth_session_model import AuthSession
from backend.app.db.auth_refresh_token_model import AuthRefreshToken
from backend.app.db.pending_registration_model import PendingRegistration
from backend.app.db.otp_challenge_model import OTPChallenge
from backend.app.db.password_reset_model import PasswordResetCredential


class AuthDatabaseConstraintTests(unittest.TestCase):

    # ======================================
    # 1. DATABASE TEST CONFIGURATION
    # ======================================

    @classmethod
    def setUpClass(cls):

        cls.database = DatabaseConnection()

        cls.addClassCleanup(cls.database.dispose)

    def setUp(self):

        self.connection = self.database.engine.connect()

        self.addCleanup(self.connection.close)

        self.transaction = self.connection.begin()

        self.addCleanup(self.transaction.rollback)

        self.now = datetime.now(timezone.utc)

    # ======================================
    # 2. TEST HELPERS
    # ======================================

    def expect_rejection(
        self,
        statement,
        sqlstate,
        constraint_name=None
    ):

        # A savepoint allows the test transaction
        # to continue after an expected rejection.

        with self.assertRaises(IntegrityError) as captured:

            with self.connection.begin_nested():

                self.connection.execute(statement)

        original_error = captured.exception.orig

        self.assertEqual(
            original_error.sqlstate,
            sqlstate
        )

        if constraint_name is not None:

            self.assertEqual(
                original_error.diag.constraint_name,
                constraint_name
            )

    def create_record(self, model, values):

        record_id = uuid4()

        self.connection.execute(
            insert(model.__table__).values(
                id=record_id,
                **values
            )
        )

        return record_id

    def user_values(self, **overrides):

        values = {
            "email": f"test-{uuid4().hex}@example.com",
            "is_active": False,
            "created_at": self.now
        }

        values.update(overrides)

        return values

    def create_user(self, **overrides):

        return self.create_record(
            User,
            self.user_values(**overrides)
        )

    def registration_values(self, **overrides):

        values = {
            "registration_token_hash": secrets.token_hex(32),
            "full_name": "Synthetic Test Customer",
            "email": f"test-{uuid4().hex}@example.com",
            "phone_number": "+12025550101",
            "created_at": self.now,
            "expires_at": self.now + timedelta(minutes=30)
        }

        values.update(overrides)

        return values

    def create_registration(self, **overrides):

        return self.create_record(
            PendingRegistration,
            self.registration_values(**overrides)
        )

    def session_values(self, user_id, **overrides):

        values = {
            "user_id": user_id,
            "access_token_hash": secrets.token_hex(32),
            "created_at": self.now,
            "access_expires_at": (
                self.now + timedelta(minutes=15)
            ),
            "expires_at": self.now + timedelta(hours=24),
            "remember_me": False
        }

        values.update(overrides)

        return values

    def create_session(self, user_id, **overrides):

        return self.create_record(
            AuthSession,
            self.session_values(user_id, **overrides)
        )

    def otp_values(self, **overrides):

        values = {
            "channel": "email",
            "purpose": "registration",
            "destination": "customer@example.com",
            "otp_digest": secrets.token_hex(32),
            "failed_attempts": 0,
            "max_attempts": 5,
            "created_at": self.now,
            "expires_at": self.now + timedelta(minutes=5)
        }

        values.update(overrides)

        return values

    def create_recovery_challenge(self, user_id):

        return self.create_record(
            OTPChallenge,
            self.otp_values(
                user_id=user_id,
                purpose="password_reset",
                consumed_at=self.now + timedelta(seconds=1)
            )
        )

    def refresh_values(self, session_id, **overrides):

        values = {
            "session_id": session_id,
            "token_hash": secrets.token_hex(32),
            "created_at": self.now,
            "expires_at": self.now + timedelta(hours=24)
        }

        values.update(overrides)

        return values

    def reset_values(
        self,
        user_id,
        challenge_id,
        **overrides
    ):

        values = {
            "user_id": user_id,
            "otp_challenge_id": challenge_id,
            "token_hash": secrets.token_hex(32),
            "created_at": self.now + timedelta(seconds=2),
            "expires_at": self.now + timedelta(minutes=10)
        }

        values.update(overrides)

        return values

    # ======================================
    # 3. USER ACCOUNT CONSTRAINT TESTS
    # ======================================

    def test_inactive_legacy_account_allowed(self):

        user_id = self.create_user()

        account = self.connection.execute(
            select(User.__table__).where(
                User.__table__.c.id == user_id
            )
        ).mappings().one()

        self.assertFalse(account["is_active"])

        self.assertIsNone(account["password_hash"])

    def test_complete_active_account_allowed(self):

        user_id = self.create_user(
            full_name="Synthetic Test Customer",
            password_hash="synthetic-test-hash",
            phone_number="+12025550101",
            email_verified_at=self.now,
            phone_verified_at=self.now,
            is_active=True
        )

        self.assertIsNotNone(user_id)

    def test_incomplete_active_account_rejected(self):

        self.expect_rejection(
            insert(User.__table__).values(
                **self.user_values(is_active=True)
            ),
            "23514",
            "ck_users_active_account_complete"
        )

    def test_uppercase_email_rejected(self):

        self.expect_rejection(
            insert(User.__table__).values(
                **self.user_values(
                    email=f"TEST-{uuid4().hex}@example.com"
                )
            ),
            "23514",
            "ck_users_email_canonical"
        )

    def test_duplicate_email_rejected(self):

        email = f"test-{uuid4().hex}@example.com"

        self.create_user(email=email)

        self.expect_rejection(
            insert(User.__table__).values(
                **self.user_values(email=email)
            ),
            "23505",
            "uq_users_email"
        )

    def test_duplicate_phone_rejected(self):

        phone = "+12025550101"

        self.create_user(phone_number=phone)

        self.expect_rejection(
            insert(User.__table__).values(
                **self.user_values(phone_number=phone)
            ),
            "23505",
            "uq_users_phone_number"
        )

    def test_invalid_phone_rejected(self):

        self.expect_rejection(
            insert(User.__table__).values(
                **self.user_values(
                    phone_number="12345"
                )
            ),
            "23514",
            "ck_users_phone_e164"
        )

    def test_blank_full_name_rejected(self):

        self.expect_rejection(
            insert(User.__table__).values(
                **self.user_values(full_name=" ")
            ),
            "23514",
            "ck_users_full_name_nonblank"
        )

    def test_blank_password_hash_rejected(self):

        self.expect_rejection(
            insert(User.__table__).values(
                **self.user_values(password_hash=" ")
            ),
            "23514",
            "ck_users_password_hash_nonblank"
        )

    def test_phone_verification_without_number_rejected(self):

        self.expect_rejection(
            insert(User.__table__).values(
                **self.user_values(
                    phone_verified_at=self.now
                )
            ),
            "23514",
            "ck_users_phone_verification_requires_number"
        )

    # ======================================
    # 4. PENDING REGISTRATION TESTS
    # ======================================

    def test_valid_pending_registration_allowed(self):

        registration_id = self.create_registration()

        self.assertIsNotNone(registration_id)

    def test_phone_verification_before_email_rejected(self):

        self.expect_rejection(
            insert(PendingRegistration.__table__).values(
                **self.registration_values(
                    phone_verified_at=self.now
                )
            ),
            "23514",
            "ck_pending_registrations_phone_verification_order"
        )

    def test_unverified_registration_consumption_rejected(self):

        self.expect_rejection(
            insert(PendingRegistration.__table__).values(
                **self.registration_values(
                    consumed_at=self.now
                )
            ),
            "23514",
            "ck_pending_registrations_consumption_requires_verification"
        )

    def test_excessive_registration_lifetime_rejected(self):

        self.expect_rejection(
            insert(PendingRegistration.__table__).values(
                **self.registration_values(
                    expires_at=self.now + timedelta(hours=2)
                )
            ),
            "23514",
            "ck_pending_registrations_maximum_lifetime"
        )

    # ======================================
    # 5. OTP CHALLENGE TESTS
    # ======================================

    def test_otp_without_owner_rejected(self):

        self.expect_rejection(
            insert(OTPChallenge.__table__).values(
                **self.otp_values()
            ),
            "23514",
            "ck_otp_challenges_valid_challenge_owner"
        )

    def test_excessive_otp_attempts_rejected(self):

        registration_id = self.create_registration()

        self.expect_rejection(
            insert(OTPChallenge.__table__).values(
                **self.otp_values(
                    pending_registration_id=registration_id,
                    failed_attempts=6
                )
            ),
            "23514",
            "ck_otp_challenges_failed_attempt_bounds"
        )

    def test_expired_otp_consumption_rejected(self):

        registration_id = self.create_registration()

        self.expect_rejection(
            insert(OTPChallenge.__table__).values(
                **self.otp_values(
                    pending_registration_id=registration_id,
                    consumed_at=self.now + timedelta(minutes=6)
                )
            ),
            "23514",
            "ck_otp_challenges_valid_consumption"
        )

    def test_invalidated_and_consumed_otp_rejected(self):

        registration_id = self.create_registration()

        self.expect_rejection(
            insert(OTPChallenge.__table__).values(
                **self.otp_values(
                    pending_registration_id=registration_id,
                    consumed_at=self.now,
                    invalidated_at=self.now
                )
            ),
            "23514",
            "ck_otp_challenges_exclusive_terminal_state"
        )

    def test_duplicate_open_registration_otp_rejected(self):

        registration_id = self.create_registration()

        self.create_record(
            OTPChallenge,
            self.otp_values(
                pending_registration_id=registration_id
            )
        )

        self.expect_rejection(
            insert(OTPChallenge.__table__).values(
                **self.otp_values(
                    pending_registration_id=registration_id
                )
            ),
            "23505",
            "uq_otp_challenges_open_registration"
        )

    def test_duplicate_open_recovery_otp_rejected(self):

        user_id = self.create_user()

        self.create_record(
            OTPChallenge,
            self.otp_values(
                user_id=user_id,
                purpose="password_reset"
            )
        )

        self.expect_rejection(
            insert(OTPChallenge.__table__).values(
                **self.otp_values(
                    user_id=user_id,
                    purpose="password_reset"
                )
            ),
            "23505",
            "uq_otp_challenges_open_recovery"
        )

    # ======================================
    # 6. AUTHENTICATION SESSION TESTS
    # ======================================

    def test_standard_session_lifetime_rejected(self):

        user_id = self.create_user()

        self.expect_rejection(
            insert(AuthSession.__table__).values(
                **self.session_values(
                    user_id,
                    expires_at=self.now + timedelta(hours=48)
                )
            ),
            "23514",
            "ck_auth_sessions_standard_session_lifetime"
        )

    def test_access_token_outliving_session_rejected(self):

        user_id = self.create_user()

        self.expect_rejection(
            insert(AuthSession.__table__).values(
                **self.session_values(
                    user_id,
                    access_expires_at=(
                        self.now + timedelta(hours=25)
                    )
                )
            ),
            "23514",
            "ck_auth_sessions_access_within_session"
        )

    def test_session_without_valid_user_rejected(self):

        self.expect_rejection(
            insert(AuthSession.__table__).values(
                **self.session_values(uuid4())
            ),
            "23503",
            "fk_auth_sessions_user_id_users"
        )

    # ======================================
    # 7. REFRESH TOKEN TESTS
    # ======================================

    def test_duplicate_unconsumed_refresh_token_rejected(self):

        user_id = self.create_user()

        session_id = self.create_session(user_id)

        self.create_record(
            AuthRefreshToken,
            self.refresh_values(session_id)
        )

        self.expect_rejection(
            insert(AuthRefreshToken.__table__).values(
                **self.refresh_values(session_id)
            ),
            "23505",
            "uq_auth_refresh_tokens_unconsumed_session"
        )

    def test_refresh_token_rotation_allowed(self):

        user_id = self.create_user()

        session_id = self.create_session(user_id)

        old_token_id = self.create_record(
            AuthRefreshToken,
            self.refresh_values(session_id)
        )

        self.connection.execute(
            update(AuthRefreshToken.__table__)
            .where(
                AuthRefreshToken.__table__.c.id
                == old_token_id
            )
            .values(
                used_at=self.now + timedelta(seconds=1)
            )
        )

        new_token_id = self.create_record(
            AuthRefreshToken,
            self.refresh_values(
                session_id,
                created_at=self.now + timedelta(seconds=1)
            )
        )

        self.assertNotEqual(
            old_token_id,
            new_token_id
        )

    # ======================================
    # 8. PASSWORD RESET CREDENTIAL TESTS
    # ======================================

    def test_duplicate_reset_challenge_rejected(self):

        user_id = self.create_user()

        challenge_id = self.create_recovery_challenge(
            user_id
        )

        self.create_record(
            PasswordResetCredential,
            self.reset_values(
                user_id,
                challenge_id,
                consumed_at=self.now + timedelta(seconds=3)
            )
        )

        self.expect_rejection(
            insert(PasswordResetCredential.__table__).values(
                **self.reset_values(
                    user_id,
                    challenge_id
                )
            ),
            "23505",
            "uq_password_reset_credentials_otp_challenge_id"
        )

    def test_duplicate_open_reset_credential_rejected(self):

        user_id = self.create_user()

        first_challenge = self.create_recovery_challenge(
            user_id
        )

        second_challenge = self.create_recovery_challenge(
            user_id
        )

        self.create_record(
            PasswordResetCredential,
            self.reset_values(
                user_id,
                first_challenge
            )
        )

        self.expect_rejection(
            insert(PasswordResetCredential.__table__).values(
                **self.reset_values(
                    user_id,
                    second_challenge
                )
            ),
            "23505",
            "uq_password_reset_credentials_open_user"
        )

    def test_expired_reset_consumption_rejected(self):

        user_id = self.create_user()

        challenge_id = self.create_recovery_challenge(
            user_id
        )

        self.expect_rejection(
            insert(PasswordResetCredential.__table__).values(
                **self.reset_values(
                    user_id,
                    challenge_id,
                    consumed_at=self.now + timedelta(minutes=11)
                )
            ),
            "23514",
            "ck_password_reset_credentials_valid_consumption"
        )


# ==========================================
# 9. RUN LIVE DATABASE TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - LIVE AUTHENTICATION DATABASE TESTS")
    print("=" * 65, flush=True)

    result = unittest.main(
        verbosity=2,
        exit=False
    )

    if not result.result.wasSuccessful():

        raise SystemExit(1)

    print("\n" + "=" * 65)
    print("FINAL AUTHENTICATION CONSTRAINT SUMMARY")
    print("=" * 65)

    print("Checks Passed:", result.result.testsRun)
    print("Checks Failed: 0")
    print("Database: PostgreSQL")
    print("Constraint enforcement: VERIFIED")
    print("Temporary test transactions: ROLLED BACK")
    print("Live Authentication Database Tests: PASSED")
    print("=" * 65)