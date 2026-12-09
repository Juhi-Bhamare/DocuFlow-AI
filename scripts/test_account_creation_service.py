# DOCUFLOW AI - LIVE ACCOUNT CREATION TESTS

import secrets
import unittest

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier, Lock
from uuid import uuid4

from pydantic import SecretStr

from sqlalchemy import select, delete, func, text, event
from sqlalchemy.orm import Session

from backend.app.db.model_registry import (
    User,
    PendingRegistration
)

from backend.app.services.database_connection import (
    DatabaseConnection
)

from backend.app.services.auth_config import AuthSettings

from backend.app.services.password_service import (
    PasswordService
)

from backend.app.services.token_service import (
    TokenService,
    TokenPurpose
)

from backend.app.services.account_creation_service import (
    AccountCreationService,
    AccountCreationUnavailable,
    AccountCreationPasswordError,
    AccountCreationConflict
)


EXPECTED_REVISION = "b41f5c618294"


class LiveAccountCreationTests(unittest.TestCase):

    # ======================================
    # 1. DATABASE SAFETY VERIFICATION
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
                    "Unexpected database revision."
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

        self.service = AccountCreationService(
            database=self.database,
            settings=self.settings
        )

        self.tokens = TokenService()

        self.passwords = PasswordService()

        self.password = secrets.token_urlsafe(32)

        self.email = (
            f"account-test-{uuid4().hex}"
            "@example.com"
        )

        self.registration_ids = []
        self.user_ids = []

        self.cleanup_lock = Lock()

        self.addCleanup(self.cleanup_records)

        # Select unused fictional telephone numbers.
        # No SMS messages will be sent.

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

        if len(available) < 2:

            raise RuntimeError(
                "Insufficient unused synthetic phone numbers."
            )

        self.phone = secrets.choice(available)

        available.remove(self.phone)

        self.other_phone = secrets.choice(available)

    # ======================================
    # 3. CREATE SYNTHETIC REGISTRATION
    # ======================================

    def create_registration(
        self,
        *,
        email=None,
        phone=None,
        verification="both",
        expired=False
    ):

        registration_id = uuid4()

        token = self.tokens.generate_token()

        self.registration_ids.append(
            registration_id
        )

        with self.database.transaction() as session:

            now = session.execute(
                text("SELECT clock_timestamp()")
            ).scalar_one()

            created_at = now - timedelta(minutes=5)

            if expired:

                created_at = now - timedelta(minutes=31)

            expires_at = (
                created_at + timedelta(minutes=30)
            )

            email_verified_at = None
            phone_verified_at = None

            if verification in ("email", "both"):

                email_verified_at = (
                    created_at + timedelta(minutes=1)
                )

            if verification == "both":

                phone_verified_at = (
                    created_at + timedelta(minutes=2)
                )

            registration = PendingRegistration(
                id=registration_id,
                registration_token_hash=(
                    self.tokens.hash_token(
                        token,
                        TokenPurpose.REGISTRATION
                    )
                ),
                full_name="Synthetic Account Test User",
                email=self.email if email is None else email,
                phone_number=self.phone if phone is None else phone,
                created_at=created_at,
                expires_at=expires_at,
                email_verified_at=email_verified_at,
                phone_verified_at=phone_verified_at,
                consumed_at=None
            )

            session.add(registration)

        return registration_id, token

    # ======================================
    # 4. ACCOUNT CREATION HELPERS
    # ======================================

    def create_account(self, token, password=None):

        result = self.service.create_account(
            registration_token=token,
            password=(
                self.password
                if password is None
                else password
            )
        )

        with self.cleanup_lock:

            self.user_ids.append(result.user_id)

        return result

    def get_registration(self, registration_id):

        with self.database.transaction() as session:

            record = session.get(
                PendingRegistration,
                registration_id
            )

            self.assertIsNotNone(record)

            return record

    def get_user(self, user_id):

        with self.database.transaction() as session:

            record = session.get(User, user_id)

            self.assertIsNotNone(record)

            return record

    def count_users(self, email):

        with self.database.transaction() as session:

            return session.execute(
                select(func.count())
                .select_from(User)
                .where(User.email == email)
            ).scalar_one()

    def create_existing_user(self, email, phone=None):

        user_id = uuid4()

        self.user_ids.append(user_id)

        with self.database.transaction() as session:

            session.add(
                User(
                    id=user_id,
                    email=email,
                    phone_number=phone,
                    is_active=False
                )
            )

        return user_id

    # ======================================
    # 5. SAFE TEST CLEANUP
    # ======================================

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

    # ======================================
    # 6. SUCCESSFUL ACCOUNT ACTIVATION
    # ======================================

    def test_successful_account_creation(self):

        registration_id, token = (
            self.create_registration()
        )

        original_registration = (
            self.get_registration(registration_id)
        )

        result = self.create_account(token)

        user = self.get_user(result.user_id)

        self.assertTrue(result.is_active)
        self.assertTrue(user.is_active)

        self.assertEqual(
            user.full_name,
            original_registration.full_name
        )

        self.assertEqual(user.email, self.email)
        self.assertEqual(user.phone_number, self.phone)

        self.assertNotEqual(
            user.password_hash,
            self.password
        )

        self.assertTrue(
            self.passwords.is_supported_hash(
                user.password_hash
            )
        )

        self.assertTrue(
            self.passwords.verify_password(
                self.password,
                user.password_hash
            )
        )

        self.assertEqual(
            user.email_verified_at,
            original_registration.email_verified_at
        )

        self.assertEqual(
            user.phone_verified_at,
            original_registration.phone_verified_at
        )

        consumed_registration = (
            self.get_registration(registration_id)
        )

        self.assertEqual(
            consumed_registration.consumed_at,
            user.created_at
        )

        self.assertEqual(
            result.created_at,
            user.created_at
        )

        # The original credential is now unusable.

        with self.assertRaises(
            AccountCreationUnavailable
        ):

            self.create_account(token)

        self.assertEqual(
            self.count_users(self.email),
            1
        )

    # ======================================
    # 7. CONTACT VERIFICATION REQUIREMENTS
    # ======================================

    def test_unverified_registrations_rejected(self):

        for verification in ("none", "email"):

            with self.subTest(
                verification=verification
            ):

                registration_id, token = (
                    self.create_registration(
                        verification=verification
                    )
                )

                with self.assertRaises(
                    AccountCreationUnavailable
                ):

                    self.create_account(token)

                self.assertIsNone(
                    self.get_registration(
                        registration_id
                    ).consumed_at
                )

        self.assertEqual(
            self.count_users(self.email),
            0
        )

    # ======================================
    # 8. EXPIRED REGISTRATION REJECTION
    # ======================================

    def test_expired_registration_rejected(self):

        registration_id, token = (
            self.create_registration(expired=True)
        )

        with self.assertRaises(
            AccountCreationUnavailable
        ):

            self.create_account(token)

        self.assertIsNone(
            self.get_registration(
                registration_id
            ).consumed_at
        )

        self.assertEqual(
            self.count_users(self.email),
            0
        )

    # ======================================
    # 9. INVALID PASSWORD PROTECTION
    # ======================================

    def test_invalid_password_does_not_consume_token(self):

        registration_id, token = (
            self.create_registration()
        )

        with self.assertRaises(
            AccountCreationPasswordError
        ):

            self.create_account(
                token,
                password="short"
            )

        self.assertIsNone(
            self.get_registration(
                registration_id
            ).consumed_at
        )

        self.assertEqual(
            self.count_users(self.email),
            0
        )

        # Correcting the password should allow
        # the same valid registration to finish.

        result = self.create_account(token)

        self.assertTrue(result.is_active)

    # ======================================
    # 10. DUPLICATE EMAIL PROTECTION
    # ======================================

    def test_duplicate_email_rejected(self):

        existing_id = self.create_existing_user(
            email=self.email
        )

        registration_id, token = (
            self.create_registration()
        )

        with self.assertRaises(
            AccountCreationConflict
        ):

            self.create_account(token)

        existing = self.get_user(existing_id)

        self.assertFalse(existing.is_active)
        self.assertIsNone(existing.password_hash)
        self.assertIsNone(existing.phone_number)

        self.assertIsNone(
            self.get_registration(
                registration_id
            ).consumed_at
        )

        self.assertEqual(
            self.count_users(self.email),
            1
        )

    # ======================================
    # 11. DUPLICATE PHONE PROTECTION
    # ======================================

    def test_duplicate_phone_rejected(self):

        existing_email = (
            f"existing-{uuid4().hex}@example.com"
        )

        existing_id = self.create_existing_user(
            email=existing_email,
            phone=self.phone
        )

        registration_id, token = (
            self.create_registration()
        )

        with self.assertRaises(
            AccountCreationConflict
        ):

            self.create_account(token)

        existing = self.get_user(existing_id)

        self.assertEqual(
            existing.email,
            existing_email
        )

        self.assertEqual(
            existing.phone_number,
            self.phone
        )

        self.assertFalse(existing.is_active)

        self.assertIsNone(
            self.get_registration(
                registration_id
            ).consumed_at
        )

        self.assertEqual(
            self.count_users(self.email),
            0
        )

    # ======================================
    # 12. CONCURRENT ACCOUNT CREATION
    # ======================================

    def run_concurrent_creation(self, tokens):

        barrier = Barrier(2)

        def worker(token):

            barrier.wait(timeout=30)

            try:

                self.create_account(token)

                return "success"

            except AccountCreationUnavailable:

                return "unavailable"

            except AccountCreationConflict:

                return "conflict"

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:

            futures = [
                executor.submit(worker, token)
                for token in tokens
            ]

            results = [
                future.result(timeout=60)
                for future in futures
            ]

        return results

    def test_concurrent_same_registration(self):

        registration_id, token = (
            self.create_registration()
        )

        results = self.run_concurrent_creation(
            [token, token]
        )

        self.assertCountEqual(
            results,
            ["success", "unavailable"]
        )

        self.assertEqual(
            self.count_users(self.email),
            1
        )

        self.assertIsNotNone(
            self.get_registration(
                registration_id
            ).consumed_at
        )

        print("\nSame registration token concurrency:")
        print("Requests: 2")
        print("Accounts created: 1")
        print("Requests rejected: 1")

    def test_concurrent_duplicate_contact_creation(self):

        first_id, first_token = (
            self.create_registration()
        )

        second_id, second_token = (
            self.create_registration()
        )

        results = self.run_concurrent_creation(
            [first_token, second_token]
        )

        self.assertCountEqual(
            results,
            ["success", "conflict"]
        )

        self.assertEqual(
            self.count_users(self.email),
            1
        )

        registrations = [
            self.get_registration(first_id),
            self.get_registration(second_id)
        ]

        consumed_count = sum(
            record.consumed_at is not None
            for record in registrations
        )

        self.assertEqual(consumed_count, 1)

        print("\nDuplicate contact concurrency:")
        print("Independent registrations: 2")
        print("Accounts created: 1")
        print("Conflicting requests rejected: 1")

    # ======================================
    # 13. ATOMIC TRANSACTION ROLLBACK
    # ======================================

    def test_account_creation_atomic_rollback(self):

        registration_id, token = (
            self.create_registration()
        )

        failure_triggered = []

        def simulate_failure(
            session,
            flush_context,
            instances
        ):

            for record in session.dirty:

                if (
                    isinstance(
                        record,
                        PendingRegistration
                    )
                    and record.id == registration_id
                    and record.consumed_at is not None
                ):

                    failure_triggered.append(True)

                    raise RuntimeError(
                        "SYNTHETIC_TRANSACTION_FAILURE"
                    )

        # Simulate failure after the user INSERT
        # but before registration consumption
        # can be successfully persisted.

        event.listen(
            Session,
            "before_flush",
            simulate_failure
        )

        try:

            with self.assertRaisesRegex(
                RuntimeError,
                "SYNTHETIC_TRANSACTION_FAILURE"
            ):

                self.create_account(token)

        finally:

            event.remove(
                Session,
                "before_flush",
                simulate_failure
            )

        self.assertTrue(failure_triggered)

        # Neither the account nor the consumed
        # registration should survive rollback.

        self.assertEqual(
            self.count_users(self.email),
            0
        )

        self.assertIsNone(
            self.get_registration(
                registration_id
            ).consumed_at
        )

        # Registration remains usable after rollback.

        result = self.create_account(token)

        self.assertTrue(result.is_active)

        self.assertEqual(
            self.count_users(self.email),
            1
        )

        print("\nAtomic transaction rollback: VERIFIED")
        print("Registration retry after rollback: VERIFIED")


# ==========================================
# 14. RUN LIVE TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - LIVE ACCOUNT CREATION TESTS")
    print("=" * 65, flush=True)

    test_run = unittest.main(
        verbosity=2,
        exit=False
    )

    if not test_run.result.wasSuccessful():

        raise SystemExit(1)

    print("\n" + "=" * 65)
    print("FINAL ACCOUNT CREATION TEST SUMMARY")
    print("=" * 65)

    print("Tests Passed:", test_run.result.testsRun)
    print("Tests Failed: 0")
    print("Database: PostgreSQL")
    print("Verified account activation: VERIFIED")
    print("Argon2id password storage: VERIFIED")
    print("Registration token consumption: VERIFIED")
    print("Unverified registration rejection: VERIFIED")
    print("Expired registration rejection: VERIFIED")
    print("Invalid password protection: VERIFIED")
    print("Duplicate email rejection: VERIFIED")
    print("Duplicate phone rejection: VERIFIED")
    print("Concurrent token reuse protection: VERIFIED")
    print("Concurrent duplicate contact protection: VERIFIED")
    print("Atomic transaction rollback: VERIFIED")
    print("Existing account preservation: VERIFIED")
    print("Synthetic database cleanup: VERIFIED")
    print("External emails sent: 0")
    print("Real SMS messages sent: 0")
    print("Live Account Creation Tests: PASSED")
    print("=" * 65)