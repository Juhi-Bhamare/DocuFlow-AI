# DOCUFLOW AI - LIVE ACCESS TOKEN AUTHENTICATION TESTS

import secrets
import unittest

from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select, delete, func, text

from backend.app.db.model_registry import (
    User,
    AuthSession,
    AuthRefreshToken
)

from backend.app.services.database_connection import (
    DatabaseConnection
)

from backend.app.services.password_service import (
    PasswordService
)

from backend.app.services.token_service import (
    TokenService,
    TokenPurpose
)

from backend.app.services.access_token_service import (
    AccessTokenService,
    AuthenticatedPrincipal,
    InvalidAccessToken
)


EXPECTED_REVISION = "d84e7b9a21c3"


class LiveAccessTokenTests(unittest.TestCase):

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

        self.service = AccessTokenService(
            self.database
        )

        self.tokens = TokenService()

        self.user_ids = []
        self.session_ids = []

        self.addCleanup(self.cleanup_records)

        self.account = self.create_account_session()

    @staticmethod
    def database_time(session):

        return session.execute(
            text("SELECT clock_timestamp()")
        ).scalar_one()

    # ==========================================
    # 3. CREATE SYNTHETIC ACCOUNT AND SESSION
    # ==========================================

    def create_account_session(self):

        user_id = uuid4()
        session_id = uuid4()

        access_token = self.tokens.generate_token()
        refresh_token = self.tokens.generate_token()

        self.user_ids.append(user_id)
        self.session_ids.append(session_id)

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

            now = self.database_time(session)

            user = User(
                id=user_id,
                full_name="Synthetic Access Token User",
                email=f"access-test-{user_id.hex}@example.com",
                phone_number=secrets.choice(available),
                password_hash=self.password_hash,
                email_verified_at=now,
                phone_verified_at=now,
                is_active=True,
                created_at=now,
                updated_at=now
            )

            session.add(user)
            session.flush()

            auth_session = AuthSession(
                id=session_id,
                user_id=user_id,
                access_token_hash=self.tokens.hash_token(
                    access_token,
                    TokenPurpose.ACCESS
                ),
                access_expires_at=(
                    now + timedelta(minutes=15)
                ),
                expires_at=(
                    now + timedelta(hours=24)
                ),
                remember_me=False,
                created_at=now,
                revoked_at=None
            )

            session.add(auth_session)
            session.flush()

            refresh = AuthRefreshToken(
                id=uuid4(),
                session_id=session_id,
                token_hash=self.tokens.hash_token(
                    refresh_token,
                    TokenPurpose.REFRESH
                ),
                created_at=now,
                expires_at=auth_session.expires_at,
                used_at=None
            )

            session.add(refresh)
            session.flush()

        return {
            "user_id": user_id,
            "session_id": session_id,
            "access_token": access_token,
            "refresh_token": refresh_token
        }

    # ==========================================
    # 4. TEST HELPERS
    # ==========================================

    def authenticate(self, token=None):

        return self.service.authenticate(
            self.account["access_token"]
            if token is None
            else token
        )

    def get_session(self):

        with self.database.transaction() as session:

            record = session.get(
                AuthSession,
                self.account["session_id"]
            )

            self.assertIsNotNone(record)

            return record

    def change_session_timestamps(
        self,
        created_offset,
        access_offset,
        session_offset
    ):

        with self.database.transaction() as session:

            now = self.database_time(session)

            record = session.get(
                AuthSession,
                self.account["session_id"]
            )

            record.created_at = now + created_offset

            record.access_expires_at = (
                now + access_offset
            )

            record.expires_at = now + session_offset

            refresh = session.execute(
                select(AuthRefreshToken).where(
                    AuthRefreshToken.session_id
                    == record.id
                )
            ).scalar_one()

            refresh.created_at = record.created_at
            refresh.expires_at = record.expires_at

    # ==========================================
    # 5. SAFE DATABASE CLEANUP
    # ==========================================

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

    # ==========================================
    # 6. VALID ACCESS TOKEN AUTHENTICATION
    # ==========================================

    def test_valid_access_token(self):

        principal = self.authenticate()

        record = self.get_session()

        self.assertIsInstance(
            principal,
            AuthenticatedPrincipal
        )

        self.assertEqual(
            principal.user_id,
            self.account["user_id"]
        )

        self.assertEqual(
            principal.session_id,
            self.account["session_id"]
        )

        self.assertEqual(
            principal.access_expires_at,
            record.access_expires_at
        )

        self.assertEqual(
            principal.session_expires_at,
            record.expires_at
        )

        for attribute in (
            "access_token",
            "access_token_hash",
            "refresh_token",
            "password_hash",
            "email",
            "phone_number"
        ):

            self.assertFalse(
                hasattr(principal, attribute)
            )

    # ==========================================
    # 7. INVALID TOKEN REJECTION
    # ==========================================

    def test_unknown_access_token_rejected(self):

        unknown_token = self.tokens.generate_token()

        with self.assertRaises(
            InvalidAccessToken
        ) as captured:

            self.authenticate(unknown_token)

        self.assertEqual(
            str(captured.exception),
            "Invalid or expired access token."
        )

    def test_malformed_tokens_rejected(self):

        for token in (
            "",
            "invalid",
            "A" * 64,
            "a" * 63,
            "a" * 65,
            None,
            123456
        ):

            with self.subTest(token_type=type(token).__name__):

                with self.assertRaises(
                    InvalidAccessToken
                ):

                    self.service.authenticate(token)

    # ==========================================
    # 8. TOKEN PURPOSE ISOLATION
    # ==========================================

    def test_refresh_token_cannot_authorize_access(self):

        with self.assertRaises(InvalidAccessToken):

            self.authenticate(
                self.account["refresh_token"]
            )

        # Rejecting a refresh token must not
        # damage the legitimate access session.

        principal = self.authenticate()

        self.assertEqual(
            principal.user_id,
            self.account["user_id"]
        )

    # ==========================================
    # 9. EXPIRED ACCESS TOKEN
    # ==========================================

    def test_expired_access_token_rejected(self):

        self.change_session_timestamps(
            created_offset=timedelta(minutes=-20),
            access_offset=timedelta(minutes=-5),
            session_offset=timedelta(hours=23)
        )

        with self.assertRaises(InvalidAccessToken):

            self.authenticate()

        record = self.get_session()

        with self.database.transaction() as session:

            now = self.database_time(session)

        self.assertLess(
            record.access_expires_at,
            now
        )

        self.assertGreater(
            record.expires_at,
            now
        )

        self.assertIsNone(record.revoked_at)

        print("\nExpired access token: REJECTED")
        print("Underlying session remains unrevoked.")

    # ==========================================
    # 10. EXPIRED AUTHENTICATION SESSION
    # ==========================================

    def test_expired_session_rejected(self):

        self.change_session_timestamps(
            created_offset=timedelta(hours=-25),
            access_offset=timedelta(hours=-2),
            session_offset=timedelta(hours=-1)
        )

        with self.assertRaises(InvalidAccessToken):

            self.authenticate()

    # ==========================================
    # 11. FUTURE SESSION REJECTION
    # ==========================================

    def test_future_session_rejected(self):

        self.change_session_timestamps(
            created_offset=timedelta(minutes=5),
            access_offset=timedelta(minutes=20),
            session_offset=timedelta(hours=23)
        )

        with self.assertRaises(InvalidAccessToken):

            self.authenticate()

    # ==========================================
    # 12. REVOKED SESSION PROTECTION
    # ==========================================

    def test_revoked_session_rejected(self):

        # Confirm that the original token works.

        self.authenticate()

        with self.database.transaction() as session:

            record = session.get(
                AuthSession,
                self.account["session_id"]
            )

            record.revoked_at = (
                self.database_time(session)
            )

        # The same token must now fail even
        # though its expiration time is in the future.

        with self.assertRaises(InvalidAccessToken):

            self.authenticate()

        print("\nPreviously valid access token: REJECTED")
        print("Session revocation enforcement: VERIFIED")

    # ==========================================
    # 13. INACTIVE ACCOUNT PROTECTION
    # ==========================================

    def test_inactive_account_rejected(self):

        self.authenticate()

        with self.database.transaction() as session:

            user = session.get(
                User,
                self.account["user_id"]
            )

            user.is_active = False

        with self.assertRaises(InvalidAccessToken):

            self.authenticate()

    # ==========================================
    # 14. AUTHENTICATED IDENTITY ISOLATION
    # ==========================================

    def test_independent_account_identity(self):

        second_account = (
            self.create_account_session()
        )

        first = self.authenticate()

        second = self.authenticate(
            second_account["access_token"]
        )

        self.assertEqual(
            first.user_id,
            self.account["user_id"]
        )

        self.assertEqual(
            second.user_id,
            second_account["user_id"]
        )

        self.assertNotEqual(
            first.user_id,
            second.user_id
        )

        self.assertNotEqual(
            first.session_id,
            second.session_id
        )

        print("\nIndependent authenticated identities: VERIFIED")

    # ==========================================
    # 15. REPLACED ACCESS TOKEN REJECTION
    # ==========================================

    def test_replaced_access_token_rejected(self):

        self.authenticate()

        replacement_token = (
            self.tokens.generate_token()
        )

        with self.database.transaction() as session:

            record = session.get(
                AuthSession,
                self.account["session_id"]
            )

            record.access_token_hash = (
                self.tokens.hash_token(
                    replacement_token,
                    TokenPurpose.ACCESS
                )
            )

        # Simulate the access hash replacement
        # that future refresh rotation will perform.

        with self.assertRaises(InvalidAccessToken):

            self.authenticate()

        principal = self.authenticate(
            replacement_token
        )

        self.assertEqual(
            principal.session_id,
            self.account["session_id"]
        )

        print("\nReplaced access token: REJECTED")
        print("Replacement access token: ACCEPTED")

    # ==========================================
    # 16. READ-ONLY AUTHENTICATION
    # ==========================================

    def test_authentication_preserves_session_state(self):

        before = self.get_session()

        for _ in range(3):

            self.authenticate()

        after = self.get_session()

        for attribute in (
            "id",
            "user_id",
            "access_token_hash",
            "created_at",
            "access_expires_at",
            "expires_at",
            "revoked_at",
            "remember_me"
        ):

            self.assertTrue(
                getattr(before, attribute)
                == getattr(after, attribute)
            )


# ==========================================
# 17. RUN LIVE TESTS
# ==========================================

if __name__ == "__main__":

    print("=" * 65)
    print("DOCUFLOW AI - LIVE ACCESS TOKEN TESTS")
    print("=" * 65, flush=True)

    test_run = unittest.main(
        verbosity=2,
        exit=False
    )

    if not test_run.result.wasSuccessful():

        raise SystemExit(1)

    print("\n" + "=" * 65)
    print("FINAL ACCESS TOKEN TEST SUMMARY")
    print("=" * 65)

    print("Tests Passed:", test_run.result.testsRun)
    print("Tests Failed: 0")
    print("Database: PostgreSQL")
    print("Valid access token authentication: VERIFIED")
    print("Unknown token rejection: VERIFIED")
    print("Malformed token rejection: VERIFIED")
    print("Refresh token purpose isolation: VERIFIED")
    print("Expired access token rejection: VERIFIED")
    print("Expired session rejection: VERIFIED")
    print("Future session rejection: VERIFIED")
    print("Revoked session rejection: VERIFIED")
    print("Inactive account rejection: VERIFIED")
    print("Independent account identities: VERIFIED")
    print("Replaced access token rejection: VERIFIED")
    print("Read-only authentication: VERIFIED")
    print("Synthetic database cleanup: VERIFIED")
    print("Live Access Token Tests: PASSED")
    print("=" * 65)