# DOCUFLOW AI - LIVE AUTHENTICATION SESSION TESTS

import secrets
import unittest

from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from pydantic import SecretStr

from sqlalchemy import (
    select, delete, func, text, tuple_, event
)

from sqlalchemy.orm import Session

from backend.app.db.model_registry import (
    User,
    AuthSession,
    AuthRefreshToken,
    AuthRateLimit
)

from backend.app.services.database_connection import DatabaseConnection
from backend.app.services.auth_config import AuthSettings
from backend.app.services.password_service import PasswordService

from backend.app.services.token_service import (
    TokenService,
    TokenPurpose
)

from backend.app.services.rate_limit_service import RateLimitService

from backend.app.services.login_credential_service import (
    LoginCredentialService,
    InvalidLoginCredentials
)

from backend.app.services.auth_session_service import AuthSessionService


EXPECTED_REVISION = "e91c6b8a207f"


class LiveAuthSessionTests(unittest.TestCase):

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

        self.credentials = LoginCredentialService(
            database=self.database,
            settings=self.settings,
            rate_limiter=self.rate_limiter
        )

        self.service = AuthSessionService(
            database=self.database,
            settings=self.settings,
            credential_service=self.credentials
        )

        self.tokens = TokenService()
        self.passwords = PasswordService()

        self.email = (
            f"session-test-{uuid4().hex}"
            "@example.com"
        )

        self.password = secrets.token_urlsafe(32)
        self.ip = "192.0.2.10"
        self.user_id = uuid4()

        self.session_ids = set()

        self.rate_buckets = [
            (
                "login_ip",
                self.rate_limiter.hash_subject(
                    "login_ip", self.ip
                )
            ),
            (
                "login_email",
                self.rate_limiter.hash_subject(
                    "login_email", self.email
                )
            )
        ]

        self.addCleanup(self.cleanup_records)

        self.create_test_user()

    # ==========================================
    # 3. CREATE SYNTHETIC VERIFIED ACCOUNT
    # ==========================================

    def create_test_user(self):

        password_hash = self.passwords.hash_password(
            self.password
        )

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

            user = User(
                id=self.user_id,
                full_name="Synthetic Session Test User",
                email=self.email,
                phone_number=secrets.choice(available),
                password_hash=password_hash,
                email_verified_at=now,
                phone_verified_at=now,
                is_active=True,
                created_at=now,
                updated_at=now
            )

            session.add(user)

    # ==========================================
    # 4. SESSION TEST HELPERS
    # ==========================================

    def login(self, **overrides):

        arguments = {
            "email": self.email,
            "password": self.password,
            "client_ip": self.ip,
            "remember_me": False
        }

        arguments.update(overrides)

        result = self.service.login(**arguments)

        self.session_ids.add(result.session_id)

        return result

    def get_session_records(self, session_id):

        with self.database.transaction() as session:

            auth_session = session.get(
                AuthSession,
                session_id
            )

            self.assertIsNotNone(auth_session)

            refresh = session.execute(
                select(AuthRefreshToken).where(
                    AuthRefreshToken.session_id
                    == session_id
                )
            ).scalar_one()

            return auth_session, refresh

    def count_sessions(self):

        with self.database.transaction() as session:

            return session.execute(
                select(func.count())
                .select_from(AuthSession)
                .where(
                    AuthSession.user_id == self.user_id
                )
            ).scalar_one()

    # ==========================================
    # 5. SAFE DATABASE CLEANUP
    # ==========================================

    def cleanup_records(self):

        counter_condition = tuple_(
            AuthRateLimit.scope,
            AuthRateLimit.subject_hash
        ).in_(self.rate_buckets)

        with self.database.transaction() as session:

            existing_sessions = session.execute(
                select(AuthSession.id).where(
                    AuthSession.user_id == self.user_id
                )
            ).scalars().all()

            self.session_ids.update(existing_sessions)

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

        # User deletion must cascade to sessions
        # and their refresh token records.

        targets = (
            (
                User,
                User.id == self.user_id
            ),
            (
                AuthSession,
                AuthSession.user_id == self.user_id
            ),
            (
                AuthRefreshToken,
                AuthRefreshToken.session_id.in_(
                    list(self.session_ids)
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

    # ==========================================
    # 6. STANDARD AUTHENTICATION SESSION
    # ==========================================

    def test_standard_session_creation(self):

        result = self.login()

        auth_session, refresh = self.get_session_records(
            result.session_id
        )

        self.assertEqual(result.user_id, self.user_id)

        self.assertEqual(
            auth_session.user_id,
            self.user_id
        )

        self.assertFalse(result.remember_me)
        self.assertFalse(auth_session.remember_me)

        self.assertIsNone(auth_session.revoked_at)
        self.assertIsNone(refresh.used_at)

        self.assertEqual(
            auth_session.access_expires_at
            - auth_session.created_at,
            timedelta(minutes=15)
        )

        self.assertEqual(
            auth_session.expires_at
            - auth_session.created_at,
            timedelta(hours=24)
        )

        self.assertEqual(
            refresh.expires_at,
            auth_session.expires_at
        )

        self.assertEqual(
            result.access_expires_at,
            auth_session.access_expires_at
        )

        self.assertEqual(
            result.session_expires_at,
            auth_session.expires_at
        )

        self.assertEqual(self.count_sessions(), 1)

    # ==========================================
    # 7. REMEMBER ME SESSION
    # ==========================================

    def test_remember_me_session_creation(self):

        result = self.login(remember_me=True)

        auth_session, refresh = self.get_session_records(
            result.session_id
        )

        self.assertTrue(result.remember_me)
        self.assertTrue(auth_session.remember_me)

        self.assertEqual(
            auth_session.expires_at
            - auth_session.created_at,
            timedelta(days=7)
        )

        self.assertEqual(
            auth_session.access_expires_at
            - auth_session.created_at,
            timedelta(minutes=15)
        )

        self.assertEqual(
            refresh.expires_at,
            auth_session.expires_at
        )

        print("\nRemember Me lifetime: 7 days")
        print("Access token lifetime: 15 minutes")

    # ==========================================
    # 8. PROTECTED TOKEN STORAGE
    # ==========================================

    def test_protected_token_storage(self):

        result = self.login()

        auth_session, refresh = self.get_session_records(
            result.session_id
        )

        self.assertTrue(
            self.tokens.is_valid_token(
                result.access_token
            )
        )

        self.assertTrue(
            self.tokens.is_valid_token(
                result.refresh_token
            )
        )

        self.assertTrue(
            result.access_token != result.refresh_token
        )

        self.assertTrue(
            auth_session.access_token_hash
            != result.access_token
        )

        self.assertTrue(
            refresh.token_hash != result.refresh_token
        )

        self.assertTrue(
            self.tokens.verify_token(
                result.access_token,
                auth_session.access_token_hash,
                TokenPurpose.ACCESS
            )
        )

        self.assertTrue(
            self.tokens.verify_token(
                result.refresh_token,
                refresh.token_hash,
                TokenPurpose.REFRESH
            )
        )

        # Tokens cannot be exchanged between purposes.

        self.assertFalse(
            self.tokens.verify_token(
                result.refresh_token,
                auth_session.access_token_hash,
                TokenPurpose.ACCESS
            )
        )

        self.assertFalse(
            self.tokens.verify_token(
                result.access_token,
                refresh.token_hash,
                TokenPurpose.REFRESH
            )
        )

        self.assertFalse(
            result.access_token in repr(result)
        )

        self.assertFalse(
            result.refresh_token in repr(result)
        )

    # ==========================================
    # 9. INDEPENDENT LOGIN SESSIONS
    # ==========================================

    def test_multiple_independent_sessions(self):

        first = self.login()

        second = self.login(remember_me=True)

        self.assertNotEqual(
            first.session_id,
            second.session_id
        )

        self.assertTrue(
            first.access_token != second.access_token
        )

        self.assertTrue(
            first.refresh_token != second.refresh_token
        )

        self.assertEqual(self.count_sessions(), 2)

        first_record, first_refresh = (
            self.get_session_records(first.session_id)
        )

        second_record, second_refresh = (
            self.get_session_records(second.session_id)
        )

        self.assertIsNone(first_record.revoked_at)
        self.assertIsNone(second_record.revoked_at)

        self.assertIsNone(first_refresh.used_at)
        self.assertIsNone(second_refresh.used_at)

        self.assertFalse(first_record.remember_me)
        self.assertTrue(second_record.remember_me)

    # ==========================================
    # 10. INVALID LOGIN PROTECTION
    # ==========================================

    def test_incorrect_password_creates_no_session(self):

        with self.assertRaises(InvalidLoginCredentials):

            self.login(
                password="Incorrect-Synthetic-Password!"
            )

        self.assertEqual(self.count_sessions(), 0)

    def test_inactive_account_creates_no_session(self):

        with self.database.transaction() as session:

            user = session.get(User, self.user_id)

            user.is_active = False

        with self.assertRaises(InvalidLoginCredentials):

            self.login()

        self.assertEqual(self.count_sessions(), 0)

    # ==========================================
    # 11. STALE CREDENTIAL PROTECTION
    # ==========================================

    def test_password_change_prevents_session_creation(self):

        original_authenticate = (
            self.credentials.authenticate
        )

        new_password = secrets.token_urlsafe(32)

        new_hash = self.passwords.hash_password(
            new_password
        )

        def authenticate_then_change_password(**kwargs):

            proof = original_authenticate(**kwargs)

            # Simulate a password change after
            # credential verification but before
            # session creation.

            with self.database.transaction() as session:

                user = session.get(User, self.user_id)

                user.password_hash = new_hash

            return proof

        with patch.object(
            self.credentials,
            "authenticate",
            side_effect=authenticate_then_change_password
        ):

            with self.assertRaises(InvalidLoginCredentials):

                self.login()

        self.assertEqual(self.count_sessions(), 0)

        result = self.login(password=new_password)

        self.assertEqual(result.user_id, self.user_id)

        self.assertEqual(self.count_sessions(), 1)

        print("\nStale credential proof: REJECTED")
        print("New password session issuance: VERIFIED")

    # ==========================================
    # 12. ATOMIC SESSION TRANSACTION ROLLBACK
    # ==========================================

    def test_refresh_failure_rolls_back_session(self):

        attempted_sessions = []

        def simulate_refresh_failure(
            session,
            flush_context,
            instances
        ):

            for record in session.new:

                if not isinstance(
                    record,
                    AuthRefreshToken
                ):

                    continue

                parent = session.get(
                    AuthSession,
                    record.session_id
                )

                if (
                    parent is not None
                    and parent.user_id == self.user_id
                ):

                    attempted_sessions.append(parent.id)

                    self.session_ids.add(parent.id)

                    raise RuntimeError(
                        "SYNTHETIC_REFRESH_INSERT_FAILURE"
                    )

        event.listen(
            Session,
            "before_flush",
            simulate_refresh_failure
        )

        try:

            with self.assertRaisesRegex(
                RuntimeError,
                "SYNTHETIC_REFRESH_INSERT_FAILURE"
            ):

                self.login()

        finally:

            event.remove(
                Session,
                "before_flush",
                simulate_refresh_failure
            )

        self.assertEqual(len(attempted_sessions), 1)

        self.assertEqual(self.count_sessions(), 0)

        with self.database.transaction() as session:

            refresh_count = session.execute(
                select(func.count())
                .select_from(AuthRefreshToken)
                .where(
                    AuthRefreshToken.session_id.in_(
                        attempted_sessions
                    )
                )
            ).scalar_one()

            self.assertEqual(refresh_count, 0)

        # A failed transaction must not prevent
        # the user from logging in again.

        result = self.login()

        self.assertEqual(result.user_id, self.user_id)

        self.assertEqual(self.count_sessions(), 1)

        print("\nSession transaction rollback: VERIFIED")
        print("Login retry after rollback: VERIFIED")


# ==========================================
# 13. RUN LIVE TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - LIVE AUTH SESSION TESTS")
    print("=" * 65, flush=True)

    test_run = unittest.main(
        verbosity=2,
        exit=False
    )

    if not test_run.result.wasSuccessful():

        raise SystemExit(1)

    print("\n" + "=" * 65)
    print("FINAL AUTH SESSION TEST SUMMARY")
    print("=" * 65)

    print("Tests Passed:", test_run.result.testsRun)
    print("Tests Failed: 0")
    print("Database: PostgreSQL")
    print("Standard session issuance: VERIFIED")
    print("Remember Me session issuance: VERIFIED")
    print("Access token expiration timestamp: VERIFIED")
    print("Protected token storage: VERIFIED")
    print("Token purpose isolation: VERIFIED")
    print("Independent login sessions: VERIFIED")
    print("Incorrect password protection: VERIFIED")
    print("Inactive account protection: VERIFIED")
    print("Stale credential protection: VERIFIED")
    print("Atomic session rollback: VERIFIED")
    print("Synthetic database cleanup: VERIFIED")
    print("Live Auth Session Tests: PASSED")
    print("=" * 65)