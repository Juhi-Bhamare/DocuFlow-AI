# DOCUFLOW AI - LIVE AUTHENTICATION DATABASE TESTS

import secrets
import unittest

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import insert, update, select, text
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

        database, username = self.connection.execute(
            text("SELECT current_database(), current_user")
        ).one()
        if (database, username) != ("docuflow_ai", "docuflow_app"):
            raise RuntimeError("Unexpected database test target.")

        self.connection.execute(text("SET LOCAL lock_timeout = '5s'"))
        self.connection.execute(text("SET LOCAL statement_timeout = '30s'"))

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
            "uq_otp_challenges_open_user_purpose"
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


    # ======================================
    # 9. CONTACT CHANGE OTP CONSTRAINT TESTS
    # ======================================

    def contact_values(self, user_id, purpose, **overrides):
        if purpose == "phone_change":
            channel, destination = "sms", "+12025550102"
        elif purpose in ("email_change", "password_reset"):
            channel, destination = "email", "replacement@example.com"
        else:
            raise ValueError("Unsupported test purpose")

        values = self.otp_values(
            user_id=user_id, purpose=purpose,
            channel=channel, destination=destination
        )
        values.update(overrides)
        return values

    def test_email_change_allowed(self):
        user_id = self.create_user()
        challenge_id = self.create_record(
            OTPChallenge, self.contact_values(user_id, "email_change")
        )
        row = self.connection.execute(
            select(OTPChallenge.__table__).where(
                OTPChallenge.__table__.c.id == challenge_id
            )
        ).mappings().one()
        self.assertEqual(row["purpose"], "email_change")
        self.assertEqual(row["user_id"], user_id)
        self.assertEqual(row["channel"], "email")
        self.assertEqual(row["destination"], "replacement@example.com")
        self.assertIsNone(row["pending_registration_id"])

    def test_phone_change_allowed(self):
        user_id = self.create_user()
        challenge_id = self.create_record(
            OTPChallenge, self.contact_values(user_id, "phone_change")
        )
        row = self.connection.execute(
            select(OTPChallenge.__table__).where(
                OTPChallenge.__table__.c.id == challenge_id
            )
        ).mappings().one()
        self.assertEqual(row["purpose"], "phone_change")
        self.assertEqual(row["user_id"], user_id)
        self.assertEqual(row["channel"], "sms")
        self.assertEqual(row["destination"], "+12025550102")
        self.assertIsNone(row["pending_registration_id"])

    def test_contact_change_wrong_channel_rejected(self):
        user_id = self.create_user()
        for purpose, channel, destination in (
            ("email_change", "sms", "+12025550102"),
            ("phone_change", "email", "replacement@example.com"),
        ):
            with self.subTest(purpose=purpose):
                self.expect_rejection(
                    insert(OTPChallenge.__table__).values(
                        **self.contact_values(user_id, purpose,
                                              channel=channel,
                                              destination=destination)
                    ),
                    "23514", "ck_otp_challenges_valid_challenge_owner"
                )

    def test_contact_change_missing_owner_rejected(self):
        for purpose in ("email_change", "phone_change"):
            with self.subTest(purpose=purpose):
                self.expect_rejection(
                    insert(OTPChallenge.__table__).values(
                        **self.contact_values(None, purpose)
                    ),
                    "23514", "ck_otp_challenges_valid_challenge_owner"
                )

    def test_contact_change_registration_owner_rejected(self):
        registration_id = self.create_registration()
        user_id = self.create_user()
        for purpose in ("email_change", "phone_change"):
            for owner in (None, user_id):
                with self.subTest(purpose=purpose, both=owner is not None):
                    self.expect_rejection(
                        insert(OTPChallenge.__table__).values(
                            **self.contact_values(owner, purpose,
                                pending_registration_id=registration_id)
                        ),
                        "23514", "ck_otp_challenges_valid_challenge_owner"
                    )

    def test_contact_change_nonexistent_user_rejected(self):
        for purpose in ("email_change", "phone_change"):
            with self.subTest(purpose=purpose):
                self.expect_rejection(
                    insert(OTPChallenge.__table__).values(
                        **self.contact_values(uuid4(), purpose)
                    ),
                    "23503", "fk_otp_challenges_user_id_users"
                )

    def test_duplicate_open_contact_change_rejected(self):
        user_id = self.create_user()
        for purpose, alternate in (
            ("email_change", "alternate@example.com"),
            ("phone_change", "+12025550103"),
        ):
            with self.subTest(purpose=purpose):
                self.create_record(OTPChallenge,
                    self.contact_values(user_id, purpose))
                self.expect_rejection(
                    insert(OTPChallenge.__table__).values(
                        **self.contact_values(user_id, purpose,
                                              destination=alternate)
                    ),
                    "23505", "uq_otp_challenges_open_user_purpose"
                )

    def test_open_user_challenges_independent_by_purpose(self):
        user_id = self.create_user()
        purposes = ("password_reset", "email_change", "phone_change")
        ids = {self.create_record(OTPChallenge,
                    self.contact_values(user_id, purpose))
               for purpose in purposes}
        rows = self.connection.execute(
            select(OTPChallenge.__table__).where(
                OTPChallenge.__table__.c.user_id == user_id,
                OTPChallenge.__table__.c.consumed_at.is_(None),
                OTPChallenge.__table__.c.invalidated_at.is_(None)
            )
        ).mappings().all()
        self.assertEqual(len(rows), 3)
        self.assertEqual({row["id"] for row in rows}, ids)
        self.assertEqual({row["purpose"] for row in rows}, set(purposes))

    def test_open_contact_challenges_independent_by_user(self):
        first, second = self.create_user(), self.create_user()
        for purpose in ("email_change", "phone_change"):
            with self.subTest(purpose=purpose):
                a = self.create_record(OTPChallenge,
                    self.contact_values(first, purpose))
                b = self.create_record(OTPChallenge,
                    self.contact_values(second, purpose))
                self.assertNotEqual(a, b)

    def test_contact_replacement_after_terminal_state(self):
        for purpose in ("email_change", "phone_change"):
            for terminal in ("consumed_at", "invalidated_at"):
                with self.subTest(purpose=purpose, terminal=terminal):
                    user_id = self.create_user()
                    old = self.create_record(OTPChallenge,
                        self.contact_values(user_id, purpose))
                    self.connection.execute(
                        update(OTPChallenge.__table__).where(
                            OTPChallenge.__table__.c.id == old
                        ).values(**{terminal: self.now + timedelta(seconds=1)})
                    )
                    replacement = self.create_record(OTPChallenge,
                        self.contact_values(user_id, purpose,
                            created_at=self.now + timedelta(seconds=2)))
                    self.assertNotEqual(old, replacement)
                    rows = self.connection.execute(
                        select(OTPChallenge.__table__).where(
                            OTPChallenge.__table__.c.user_id == user_id
                        )
                    ).mappings().all()
                    self.assertEqual(len(rows), 2)
                    by_id = {row["id"]: row for row in rows}
                    self.assertIsNotNone(by_id[old][terminal])
                    self.assertIsNone(by_id[replacement]["consumed_at"])
                    self.assertIsNone(by_id[replacement]["invalidated_at"])

    def test_expired_or_exhausted_contact_still_blocks_replacement(self):
        for purpose in ("email_change", "phone_change"):
            for overrides in (
                {"created_at": self.now - timedelta(minutes=6),
                 "expires_at": self.now - timedelta(minutes=1)},
                {"failed_attempts": 5},
            ):
                with self.subTest(purpose=purpose, overrides=overrides):
                    user_id = self.create_user()
                    self.create_record(OTPChallenge,
                        self.contact_values(user_id, purpose, **overrides))
                    self.expect_rejection(
                        insert(OTPChallenge.__table__).values(
                            **self.contact_values(user_id, purpose)
                        ),
                        "23505", "uq_otp_challenges_open_user_purpose"
                    )

    def test_contact_invalid_destination_rejected(self):
        user_id = self.create_user()
        for purpose, destination in (
            ("email_change", "UPPER@example.com"),
            ("phone_change", "12345"),
        ):
            with self.subTest(purpose=purpose):
                self.expect_rejection(
                    insert(OTPChallenge.__table__).values(
                        **self.contact_values(user_id, purpose,
                                              destination=destination)
                    ),
                    "23514", "ck_otp_challenges_valid_destination"
                )


# ==========================================
# 10. RUN LIVE DATABASE TESTS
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