# DOCUFLOW AI - LIVE SESSION REVOCATION TESTS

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
    InvalidRefreshToken
)

from backend.app.services.session_revocation_service import (
    SessionRevocationService
)


EXPECTED_REVISION = "d84e7b9a21c3"


class LiveSessionRevocationTests(unittest.TestCase):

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

        self.service = SessionRevocationService(
            self.database
        )

        self.access_service = AccessTokenService(
            self.database
        )

        self.refresh_service = RefreshTokenService(
            self.database,
            self.settings
        )

        self.user_ids = []
        self.session_ids = []

        self.addCleanup(self.cleanup_records)

        self.user_id = self.create_user()

        self.current = self.create_session(
            self.user_id
        )

    @staticmethod
    def database_time(session):

        return session.execute(
            text("SELECT clock_timestamp()")
        ).scalar_one()

    # ======================================
    # 3. CREATE SYNTHETIC ACCOUNT
    # ======================================

    def create_user(self):

        user_id = uuid4()

        self.user_ids.append(user_id)

        candidates = [
            f"+1202555{number:04d}"
            for number in range(100, 200)
        ]

        with self.database.transaction() as session:

            used_numbers = set(
                session.execute(
                    select(User.phone_number).where(
                        User.phone_number.in_(
                            candidates
                        )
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

            now = self.database_time(session)

            session.add(
                User(
                    id=user_id,
                    full_name="Synthetic Logout Test User",
                    email=f"logout-test-{user_id.hex}@example.com",
                    phone_number=secrets.choice(available),
                    password_hash=self.password_hash,
                    email_verified_at=now,
                    phone_verified_at=now,
                    is_active=True,
                    created_at=now,
                    updated_at=now
                )
            )

        return user_id

    # ======================================
    # 4. CREATE SYNTHETIC SESSION
    # ======================================

    def create_session(
        self,
        user_id,
        *,
        expired_access=False,
        expired_session=False,
        revoked=False
    ):

        session_id = uuid4()

        self.session_ids.append(session_id)

        access_token = self.tokens.generate_token()

        refresh_token = self.tokens.generate_token()

        with self.database.transaction() as session:

            now = self.database_time(session)

            created_at = (
                now - timedelta(minutes=1)
            )

            if expired_access:

                created_at = (
                    now - timedelta(minutes=20)
                )

            if expired_session:

                created_at = (
                    now - timedelta(hours=25)
                )

            expires_at = (
                created_at + timedelta(hours=24)
            )

            access_expires_at = (
                created_at + timedelta(minutes=15)
            )

            session.add(
                AuthSession(
                    id=session_id,
                    user_id=user_id,
                    access_token_hash=self.tokens.hash_token(
                        access_token,
                        TokenPurpose.ACCESS
                    ),
                    created_at=created_at,
                    access_expires_at=access_expires_at,
                    expires_at=expires_at,
                    remember_me=False,
                    revoked_at=now if revoked else None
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
            "user_id": user_id,
            "session_id": session_id,
            "access_token": access_token,
            "refresh_token": refresh_token
        }

    # ======================================
    # 5. TEST HELPERS
    # ======================================

    def get_session(self, session_id):

        with self.database.transaction() as session:

            record = session.get(
                AuthSession,
                session_id
            )

            self.assertIsNotNone(record)

            return record

    def assert_session_revoked(self, credentials):

        record = self.get_session(
            credentials["session_id"]
        )

        self.assertIsNotNone(record.revoked_at)

        with self.assertRaises(InvalidAccessToken):

            self.access_service.authenticate(
                credentials["access_token"]
            )

        with self.assertRaises(InvalidRefreshToken):

            self.refresh_service.rotate(
                credentials["refresh_token"]
            )

    # ======================================
    # 6. SAFE DATABASE CLEANUP
    # ======================================

    def cleanup_records(self):

        with self.database.transaction() as session:

            session.execute(
                delete(User).where(
                    User.id.in_(self.user_ids)
                )
            )

        targets = (
            (
                User,
                User.id.in_(self.user_ids)
            ),
            (
                AuthSession,
                AuthSession.user_id.in_(self.user_ids)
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
                    "Synthetic test records remain."
                )

    # ======================================
    # 7. CURRENT DEVICE LOGOUT
    # ======================================

    def test_current_session_logout(self):

        independent = self.create_session(
            self.user_id
        )

        self.access_service.authenticate(
            self.current["access_token"]
        )

        result = self.service.logout_current(
            self.current["refresh_token"]
        )

        self.assertTrue(result)

        self.assert_session_revoked(self.current)

        original_revocation = self.get_session(
            self.current["session_id"]
        ).revoked_at

        # Repeated logout must not change the
        # original revocation timestamp.

        repeated = self.service.logout_current(
            self.current["refresh_token"]
        )

        self.assertFalse(repeated)

        self.assertEqual(
            self.get_session(
                self.current["session_id"]
            ).revoked_at,
            original_revocation
        )

        principal = self.access_service.authenticate(
            independent["access_token"]
        )

        self.assertEqual(
            principal.session_id,
            independent["session_id"]
        )

        print("\nCurrent device logout: VERIFIED")
        print("Independent device: UNAFFECTED")
        print("Repeated logout: SAFE")

    # ======================================
    # 8. LOGOUT WITH EXPIRED ACCESS TOKEN
    # ======================================

    def test_logout_with_expired_access_token(self):

        credentials = self.create_session(
            self.user_id,
            expired_access=True
        )

        with self.assertRaises(InvalidAccessToken):

            self.access_service.authenticate(
                credentials["access_token"]
            )

        result = self.service.logout_current(
            credentials["refresh_token"]
        )

        self.assertTrue(result)

        self.assert_session_revoked(credentials)

    # ======================================
    # 9. LOGOUT FROM ALL DEVICES
    # ======================================

    def test_logout_all_devices_and_account_isolation(self):

        second = self.create_session(
            self.user_id
        )

        expired = self.create_session(
            self.user_id,
            expired_session=True
        )

        previously_revoked = self.create_session(
            self.user_id,
            revoked=True
        )

        previous_timestamp = self.get_session(
            previously_revoked["session_id"]
        ).revoked_at

        other_user_id = self.create_user()

        other_account = self.create_session(
            other_user_id
        )

        count = self.service.logout_all(
            self.current["access_token"]
        )

        self.assertEqual(count, 2)

        self.assert_session_revoked(self.current)
        self.assert_session_revoked(second)

        # Expired sessions do not require
        # additional revocation.

        self.assertIsNone(
            self.get_session(
                expired["session_id"]
            ).revoked_at
        )

        # Existing revocation history is preserved.

        self.assertEqual(
            self.get_session(
                previously_revoked["session_id"]
            ).revoked_at,
            previous_timestamp
        )

        # A different user's account must
        # remain completely unaffected.

        principal = self.access_service.authenticate(
            other_account["access_token"]
        )

        self.assertEqual(
            principal.user_id,
            other_user_id
        )

        self.assertIsNone(
            self.get_session(
                other_account["session_id"]
            ).revoked_at
        )

        refreshed = self.refresh_service.rotate(
            other_account["refresh_token"]
        )

        self.assertEqual(
            refreshed.user_id,
            other_user_id
        )

        print("\nUser sessions revoked: 2")
        print("Other account: UNAFFECTED")
        print("Existing revocation history: PRESERVED")

    # ======================================
    # 10. INVALID TOKEN PROTECTION
    # ======================================

    def test_invalid_and_wrong_purpose_tokens(self):

        for token in (
            "",
            None,
            "invalid-token",
            self.tokens.generate_token(),
            self.current["access_token"]
        ):

            self.assertFalse(
                self.service.logout_current(token)
            )

        for token in (
            "",
            None,
            "invalid-token",
            self.tokens.generate_token(),
            self.current["refresh_token"]
        ):

            with self.assertRaises(InvalidAccessToken):

                self.service.logout_all(token)

        self.assertIsNone(
            self.get_session(
                self.current["session_id"]
            ).revoked_at
        )

        self.access_service.authenticate(
            self.current["access_token"]
        )

    # ======================================
    # 11. CONSUMED REFRESH TOKEN LOGOUT
    # ======================================

    def test_consumed_refresh_token_can_revoke_session(self):

        replacement = self.refresh_service.rotate(
            self.current["refresh_token"]
        )

        self.access_service.authenticate(
            replacement.access_token
        )

        # A previously consumed refresh token
        # may revoke its own session.

        result = self.service.logout_current(
            self.current["refresh_token"]
        )

        self.assertTrue(result)

        with self.assertRaises(InvalidAccessToken):

            self.access_service.authenticate(
                replacement.access_token
            )

        with self.assertRaises(InvalidRefreshToken):

            self.refresh_service.rotate(
                replacement.refresh_token
            )

        self.assertIsNotNone(
            self.get_session(
                self.current["session_id"]
            ).revoked_at
        )

    # ======================================
    # 12. CONCURRENT REFRESH AND LOGOUT
    # ======================================

    def test_concurrent_refresh_and_logout(self):

        barrier = Barrier(2)

        def refresh_worker():

            barrier.wait(timeout=30)

            try:

                return self.refresh_service.rotate(
                    self.current["refresh_token"]
                )

            except InvalidRefreshToken:

                return None

        def logout_worker():

            barrier.wait(timeout=30)

            return self.service.logout_current(
                self.current["refresh_token"]
            )

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:

            refresh_future = executor.submit(
                refresh_worker
            )

            logout_future = executor.submit(
                logout_worker
            )

            replacement = refresh_future.result(
                timeout=60
            )

            logged_out = logout_future.result(
                timeout=60
            )

        self.assertTrue(logged_out)

        self.assert_session_revoked(self.current)

        # If refresh occurred first, its replacement
        # tokens must also become unusable.

        if replacement is not None:

            with self.assertRaises(InvalidAccessToken):

                self.access_service.authenticate(
                    replacement.access_token
                )

            with self.assertRaises(InvalidRefreshToken):

                self.refresh_service.rotate(
                    replacement.refresh_token
                )

        print("\nConcurrent refresh and logout: VERIFIED")

        print(
            "Refresh completed before logout:",
            "YES" if replacement is not None else "NO"
        )

        print("Final session state: REVOKED")

    # ======================================
    # 13. REVOCATION TRANSACTION ROLLBACK
    # ======================================

    def test_failed_revocation_rolls_back(self):

        failure_triggered = []

        def simulate_failure(
            session,
            flush_context,
            instances
        ):

            for record in session.dirty:

                if (
                    isinstance(record, AuthSession)
                    and record.id
                    == self.current["session_id"]
                    and record.revoked_at is not None
                ):

                    failure_triggered.append(True)

                    raise RuntimeError(
                        "SYNTHETIC_REVOCATION_FAILURE"
                    )

        event.listen(
            Session,
            "before_flush",
            simulate_failure
        )

        try:

            with self.assertRaisesRegex(
                RuntimeError,
                "SYNTHETIC_REVOCATION_FAILURE"
            ):

                self.service.logout_current(
                    self.current["refresh_token"]
                )

        finally:

            event.remove(
                Session,
                "before_flush",
                simulate_failure
            )

        self.assertEqual(
            len(failure_triggered),
            1
        )

        self.assertIsNone(
            self.get_session(
                self.current["session_id"]
            ).revoked_at
        )

        # The original session remains usable
        # because the failed logout rolled back.

        self.access_service.authenticate(
            self.current["access_token"]
        )

        # Retrying logout must succeed.

        self.assertTrue(
            self.service.logout_current(
                self.current["refresh_token"]
            )
        )

        self.assert_session_revoked(self.current)

        print("\nRevocation rollback: VERIFIED")
        print("Logout retry after rollback: VERIFIED")

    # ======================================
    # 14. REPLACED ACCESS TOKEN PROTECTION
    # ======================================

    def test_replaced_access_token_cannot_logout_all(self):

        replacement = self.refresh_service.rotate(
            self.current["refresh_token"]
        )

        with self.assertRaises(InvalidAccessToken):

            self.service.logout_all(
                self.current["access_token"]
            )

        self.assertIsNone(
            self.get_session(
                self.current["session_id"]
            ).revoked_at
        )

        count = self.service.logout_all(
            replacement.access_token
        )

        self.assertEqual(count, 1)

        with self.assertRaises(InvalidAccessToken):

            self.access_service.authenticate(
                replacement.access_token
            )

        with self.assertRaises(InvalidRefreshToken):

            self.refresh_service.rotate(
                replacement.refresh_token
            )

    # ======================================
    # 15. EXPIRED SESSION PROTECTION
    # ======================================

    def test_expired_session_logout(self):

        expired = self.create_session(
            self.user_id,
            expired_session=True
        )

        self.assertFalse(
            self.service.logout_current(
                expired["refresh_token"]
            )
        )

        with self.assertRaises(InvalidAccessToken):

            self.service.logout_all(
                expired["access_token"]
            )

        self.assertIsNone(
            self.get_session(
                expired["session_id"]
            ).revoked_at
        )


# ==========================================
# 16. RUN LIVE TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - LIVE SESSION REVOCATION TESTS")
    print("=" * 65, flush=True)

    test_run = unittest.main(
        verbosity=2,
        exit=False
    )

    if not test_run.result.wasSuccessful():

        raise SystemExit(1)

    print("\n" + "=" * 65)
    print("FINAL SESSION REVOCATION TEST SUMMARY")
    print("=" * 65)

    print("Tests Passed:", test_run.result.testsRun)
    print("Tests Failed: 0")
    print("Database: PostgreSQL")
    print("Current session logout: VERIFIED")
    print("Repeated logout safety: VERIFIED")
    print("Independent session preservation: VERIFIED")
    print("Logout with expired access token: VERIFIED")
    print("Logout from all devices: VERIFIED")
    print("Cross-account isolation: VERIFIED")
    print("Invalid token protection: VERIFIED")
    print("Consumed refresh token logout: VERIFIED")
    print("Concurrent refresh and logout: VERIFIED")
    print("Atomic revocation rollback: VERIFIED")
    print("Replaced access token rejection: VERIFIED")
    print("Expired session protection: VERIFIED")
    print("Synthetic database cleanup: VERIFIED")
    print("Live Session Revocation Tests: PASSED")
    print("=" * 65)