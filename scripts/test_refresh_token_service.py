# DOCUFLOW AI - LIVE REFRESH TOKEN SERVICE TESTS

import secrets
import unittest

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

from pydantic import SecretStr
from sqlalchemy import select, delete, func, text, event
from sqlalchemy.orm import Session

from backend.app.db.model_registry import (
    User,
    AuthSession,
    AuthRefreshToken
)

from backend.app.services.database_connection import DatabaseConnection
from backend.app.services.auth_config import AuthSettings
from backend.app.services.password_service import PasswordService

from backend.app.services.token_service import (
    TokenService,
    TokenPurpose
)

from backend.app.services.access_token_service import (
    AccessTokenService,
    InvalidAccessToken
)

from backend.app.services.refresh_token_service import (
    RefreshTokenService,
    InvalidRefreshToken,
    RefreshTokenReplayDetected
)


EXPECTED_REVISION = "b41f5c618294"


class LiveRefreshTokenTests(unittest.TestCase):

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

        self.tokens = TokenService()

        self.service = RefreshTokenService(
            self.database,
            self.settings
        )

        self.access_service = AccessTokenService(
            self.database
        )

        self.user_id = uuid4()
        self.session_ids = []

        self.addCleanup(self.cleanup_records)

        self.create_user()
        self.original = self.create_session()

    @staticmethod
    def database_time(session):

        return session.execute(
            text("SELECT clock_timestamp()")
        ).scalar_one()

    # ======================================
    # 3. CREATE SYNTHETIC USER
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
                    full_name="Synthetic Refresh Test User",
                    email=(
                        f"refresh-test-{self.user_id.hex}"
                        "@example.com"
                    ),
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
    # 4. CREATE SYNTHETIC SESSION
    # ======================================

    def create_session(
        self,
        remember_me=False,
        remaining_seconds=None
    ):

        session_id = uuid4()

        self.session_ids.append(session_id)

        access_token = self.tokens.generate_token()
        refresh_token = self.tokens.generate_token()

        lifetime = (
            timedelta(days=7)
            if remember_me
            else timedelta(hours=24)
        )

        with self.database.transaction() as session:

            now = self.database_time(session)

            if remaining_seconds is None:

                # Start with an expired access token
                # but a valid authentication session.

                created_at = now - timedelta(hours=1)
                expires_at = created_at + lifetime

            else:

                expires_at = now + timedelta(
                    seconds=remaining_seconds
                )

                created_at = expires_at - lifetime

            access_expires_at = min(
                created_at + timedelta(minutes=15),
                expires_at
            )

            session.add(
                AuthSession(
                    id=session_id,
                    user_id=self.user_id,
                    access_token_hash=self.tokens.hash_token(
                        access_token,
                        TokenPurpose.ACCESS
                    ),
                    created_at=created_at,
                    access_expires_at=access_expires_at,
                    expires_at=expires_at,
                    remember_me=remember_me,
                    revoked_at=None
                )
            )

            session.flush()

            session.add(
                AuthRefreshToken(
                    id=uuid4(),
                    session_id=session_id,
                    token_hash=self.tokens.hash_token(
                        refresh_token,
                        TokenPurpose.REFRESH
                    ),
                    created_at=created_at,
                    expires_at=expires_at,
                    used_at=None
                )
            )

        return {
            "session_id": session_id,
            "access_token": access_token,
            "refresh_token": refresh_token,
            "expires_at": expires_at
        }

    # ======================================
    # 5. DATABASE INSPECTION HELPERS
    # ======================================

    def get_session(self, session_id):

        with self.database.transaction() as session:

            record = session.get(
                AuthSession,
                session_id
            )

            self.assertIsNotNone(record)

            return record

    def get_refresh_records(self, session_id):

        with self.database.transaction() as session:

            return session.execute(
                select(AuthRefreshToken)
                .where(
                    AuthRefreshToken.session_id
                    == session_id
                )
                .order_by(
                    AuthRefreshToken.created_at,
                    AuthRefreshToken.id
                )
            ).scalars().all()

    def rotate(self):

        return self.service.rotate(
            self.original["refresh_token"]
        )

    # ======================================
    # 6. SAFE DATABASE CLEANUP
    # ======================================

    def cleanup_records(self):

        with self.database.transaction() as session:

            session.execute(
                delete(User).where(
                    User.id == self.user_id
                )
            )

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
                    self.session_ids
                )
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
                    "Synthetic records remain."
                )

    # ======================================
    # 7. SUCCESSFUL TOKEN ROTATION
    # ======================================

    def test_successful_rotation(self):

        session_id = self.original["session_id"]

        before = self.get_session(session_id)

        with self.assertRaises(InvalidAccessToken):

            self.access_service.authenticate(
                self.original["access_token"]
            )

        result = self.rotate()

        after = self.get_session(session_id)

        records = self.get_refresh_records(session_id)

        self.assertEqual(result.user_id, self.user_id)
        self.assertEqual(result.session_id, session_id)

        self.assertEqual(
            result.session_expires_at,
            before.expires_at
        )

        self.assertEqual(
            after.expires_at,
            before.expires_at
        )

        self.assertTrue(
            before.access_token_hash
            != after.access_token_hash
        )

        self.assertEqual(len(records), 2)

        consumed = [
            record for record in records
            if record.used_at is not None
        ]

        unused = [
            record for record in records
            if record.used_at is None
        ]

        self.assertEqual(len(consumed), 1)
        self.assertEqual(len(unused), 1)

        self.assertTrue(
            self.tokens.verify_token(
                self.original["refresh_token"],
                consumed[0].token_hash,
                TokenPurpose.REFRESH
            )
        )

        self.assertTrue(
            self.tokens.verify_token(
                result.refresh_token,
                unused[0].token_hash,
                TokenPurpose.REFRESH
            )
        )

        self.assertTrue(
            self.tokens.verify_token(
                result.access_token,
                after.access_token_hash,
                TokenPurpose.ACCESS
            )
        )

        principal = self.access_service.authenticate(
            result.access_token
        )

        self.assertEqual(principal.session_id, session_id)

        # Rotate the replacement token again.

        second = self.service.rotate(
            result.refresh_token
        )

        with self.assertRaises(InvalidAccessToken):

            self.access_service.authenticate(
                result.access_token
            )

        principal = self.access_service.authenticate(
            second.access_token
        )

        self.assertEqual(principal.session_id, session_id)

        records = self.get_refresh_records(session_id)

        self.assertEqual(len(records), 3)

        self.assertEqual(
            sum(record.used_at is None for record in records),
            1
        )

        print("\nSuccessive refresh rotations: VERIFIED")
        print("Previous access token replacement: VERIFIED")
        print("Exactly one unused refresh token: VERIFIED")

    # ======================================
    # 8. REPLAY AND SESSION ISOLATION
    # ======================================

    def test_replay_revokes_only_affected_session(self):

        independent = self.create_session()

        independent_result = self.service.rotate(
            independent["refresh_token"]
        )

        replacement = self.rotate()

        with self.assertRaises(
            RefreshTokenReplayDetected
        ):

            self.rotate()

        affected = self.get_session(
            self.original["session_id"]
        )

        self.assertIsNotNone(affected.revoked_at)

        with self.assertRaises(InvalidAccessToken):

            self.access_service.authenticate(
                replacement.access_token
            )

        with self.assertRaises(InvalidRefreshToken):

            self.service.rotate(
                replacement.refresh_token
            )

        unaffected = self.get_session(
            independent["session_id"]
        )

        self.assertIsNone(unaffected.revoked_at)

        principal = self.access_service.authenticate(
            independent_result.access_token
        )

        self.assertEqual(
            principal.session_id,
            independent["session_id"]
        )

        print("\nConsumed refresh token replay: DETECTED")
        print("Affected session: REVOKED")
        print("Independent session: UNAFFECTED")

    # ======================================
    # 9. CONCURRENT REFRESH REQUESTS
    # ======================================

    def test_concurrent_refresh_replay(self):

        barrier = Barrier(2)

        def worker():

            barrier.wait(timeout=30)

            try:

                result = self.rotate()

                return "success", result

            except RefreshTokenReplayDetected:

                return "replay", None

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:

            futures = [
                executor.submit(worker)
                for _ in range(2)
            ]

            outcomes = [
                future.result(timeout=60)
                for future in futures
            ]

        self.assertCountEqual(
            [status for status, _ in outcomes],
            ["success", "replay"]
        )

        successful = next(
            result
            for status, result in outcomes
            if status == "success"
        )

        record = self.get_session(
            self.original["session_id"]
        )

        self.assertIsNotNone(record.revoked_at)

        with self.assertRaises(InvalidAccessToken):

            self.access_service.authenticate(
                successful.access_token
            )

        with self.assertRaises(InvalidRefreshToken):

            self.service.rotate(
                successful.refresh_token
            )

        records = self.get_refresh_records(
            self.original["session_id"]
        )

        self.assertEqual(len(records), 2)

        self.assertEqual(
            sum(record.used_at is not None for record in records),
            1
        )

        print("\nConcurrent refresh requests: 2")
        print("Successful rotations: 1")
        print("Detected replay requests: 1")
        print("Affected session revoked: YES")

    # ======================================
    # 10. ATOMIC ROTATION ROLLBACK
    # ======================================

    def test_failed_rotation_rolls_back(self):

        session_id = self.original["session_id"]

        before = self.get_session(session_id)

        failure_triggered = []

        def simulate_failure(
            session,
            flush_context,
            instances
        ):

            for record in session.new:

                if (
                    isinstance(record, AuthRefreshToken)
                    and record.session_id == session_id
                ):

                    failure_triggered.append(True)

                    raise RuntimeError(
                        "SYNTHETIC_ROTATION_FAILURE"
                    )

        event.listen(
            Session,
            "before_flush",
            simulate_failure
        )

        try:

            with self.assertRaisesRegex(
                RuntimeError,
                "SYNTHETIC_ROTATION_FAILURE"
            ):

                self.rotate()

        finally:

            event.remove(
                Session,
                "before_flush",
                simulate_failure
            )

        self.assertEqual(len(failure_triggered), 1)

        after = self.get_session(session_id)

        self.assertTrue(
            before.access_token_hash
            == after.access_token_hash
        )

        self.assertEqual(
            before.access_expires_at,
            after.access_expires_at
        )

        self.assertIsNone(after.revoked_at)

        records = self.get_refresh_records(session_id)

        self.assertEqual(len(records), 1)

        self.assertIsNone(records[0].used_at)

        # Original refresh token remains usable.

        result = self.rotate()

        principal = self.access_service.authenticate(
            result.access_token
        )

        self.assertEqual(principal.session_id, session_id)

        print("\nFailed rotation rollback: VERIFIED")
        print("Original refresh token retry: VERIFIED")

    # ======================================
    # 11. ABSOLUTE SESSION EXPIRATION
    # ======================================

    def test_access_expiration_capped_by_session(self):

        short_session = self.create_session(
            remaining_seconds=120
        )

        result = self.service.rotate(
            short_session["refresh_token"]
        )

        self.assertEqual(
            result.access_expires_at,
            short_session["expires_at"]
        )

        self.assertEqual(
            result.session_expires_at,
            short_session["expires_at"]
        )

    def test_remember_me_expiration_preserved(self):

        remembered = self.create_session(
            remember_me=True
        )

        result = self.service.rotate(
            remembered["refresh_token"]
        )

        self.assertTrue(result.remember_me)

        self.assertEqual(
            result.session_expires_at,
            remembered["expires_at"]
        )

        second = self.service.rotate(
            result.refresh_token
        )

        self.assertEqual(
            second.session_expires_at,
            remembered["expires_at"]
        )

    # ======================================
    # 12. EXPIRED SESSION PROTECTION
    # ======================================

    def test_expired_session_rejected(self):

        expired = self.create_session(
            remaining_seconds=-60
        )

        with self.assertRaises(InvalidRefreshToken):

            self.service.rotate(
                expired["refresh_token"]
            )

        records = self.get_refresh_records(
            expired["session_id"]
        )

        self.assertEqual(len(records), 1)

        self.assertIsNone(records[0].used_at)

    # ======================================
    # 13. REVOKED SESSION PROTECTION
    # ======================================

    def test_revoked_session_rejected(self):

        with self.database.transaction() as session:

            record = session.get(
                AuthSession,
                self.original["session_id"]
            )

            record.revoked_at = self.database_time(session)

        with self.assertRaises(InvalidRefreshToken):

            self.rotate()

        records = self.get_refresh_records(
            self.original["session_id"]
        )

        self.assertEqual(len(records), 1)

        self.assertIsNone(records[0].used_at)

    # ======================================
    # 14. INACTIVE USER PROTECTION
    # ======================================

    def test_inactive_user_rejected(self):

        with self.database.transaction() as session:

            user = session.get(
                User,
                self.user_id
            )

            user.is_active = False

        with self.assertRaises(InvalidRefreshToken):

            self.rotate()

        records = self.get_refresh_records(
            self.original["session_id"]
        )

        self.assertEqual(len(records), 1)

        self.assertIsNone(records[0].used_at)

    # ======================================
    # 15. TOKEN PURPOSE ISOLATION
    # ======================================

    def test_invalid_and_wrong_purpose_tokens(self):

        invalid_tokens = (
            "",
            "invalid-token",
            None,
            self.tokens.generate_token(),
            self.original["access_token"]
        )

        for token in invalid_tokens:

            with self.assertRaises(InvalidRefreshToken):

                self.service.rotate(token)

        records = self.get_refresh_records(
            self.original["session_id"]
        )

        self.assertEqual(len(records), 1)

        self.assertIsNone(records[0].used_at)

        # Invalid requests do not damage
        # the original legitimate session.

        result = self.rotate()

        self.assertEqual(
            result.session_id,
            self.original["session_id"]
        )


# ==========================================
# 16. RUN LIVE TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - LIVE REFRESH TOKEN TESTS")
    print("=" * 65, flush=True)

    test_run = unittest.main(
        verbosity=2,
        exit=False
    )

    if not test_run.result.wasSuccessful():
        raise SystemExit(1)

    print("\n" + "=" * 65)
    print("FINAL REFRESH TOKEN TEST SUMMARY")
    print("=" * 65)

    print("Tests Passed:", test_run.result.testsRun)
    print("Tests Failed: 0")
    print("Database: PostgreSQL")
    print("Refresh token rotation: VERIFIED")
    print("Access token replacement: VERIFIED")
    print("Single unused refresh token: VERIFIED")
    print("Replay detection: VERIFIED")
    print("Concurrent replay protection: VERIFIED")
    print("Session revocation persistence: VERIFIED")
    print("Independent session isolation: VERIFIED")
    print("Atomic rotation rollback: VERIFIED")
    print("Absolute session expiration: VERIFIED")
    print("Remember Me expiration: VERIFIED")
    print("Expired session rejection: VERIFIED")
    print("Revoked session rejection: VERIFIED")
    print("Inactive account rejection: VERIFIED")
    print("Token purpose isolation: VERIFIED")
    print("Synthetic database cleanup: VERIFIED")
    print("Live Refresh Token Tests: PASSED")
    print("=" * 65)