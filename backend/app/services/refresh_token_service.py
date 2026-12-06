# DOCUFLOW AI - REFRESH TOKEN ROTATION SERVICE

from datetime import timedelta
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from backend.app.db.model_registry import (
    User,
    AuthSession,
    AuthRefreshToken
)

from .database_connection import DatabaseConnection
from .auth_config import AuthSettings
from .password_service import PasswordService
from .auth_session_service import AuthSessionResult

from .token_service import (
    TokenService,
    TokenPurpose,
    TokenValidationError
)


# ==========================================
# 1. CUSTOM EXCEPTIONS
# ==========================================

class RefreshTokenError(RuntimeError):
    """Refresh token operation failed."""


class InvalidRefreshToken(RefreshTokenError):
    """Refresh credential is invalid or unavailable."""


class RefreshTokenReplayDetected(InvalidRefreshToken):
    """A previously consumed refresh token was reused."""


# ==========================================
# 2. REFRESH TOKEN SERVICE
# ==========================================

class RefreshTokenService:

    def __init__(
        self,
        database: DatabaseConnection,
        settings: AuthSettings
    ):

        if not isinstance(settings, AuthSettings):

            raise RefreshTokenError(
                "Invalid authentication settings."
            )

        self._database = database
        self._settings = settings
        self._tokens = TokenService()

    @staticmethod
    def _invalid_token():

        return InvalidRefreshToken(
            "Invalid or expired refresh token."
        )

    # ======================================
    # 3. PROTECT SUPPLIED TOKEN
    # ======================================

    def _hash_refresh_token(
        self,
        refresh_token: str
    ) -> str:

        try:

            return self._tokens.hash_token(
                refresh_token,
                TokenPurpose.REFRESH
            )

        except TokenValidationError:

            raise self._invalid_token() from None

    # ======================================
    # 4. LOCK AUTHENTICATION RECORDS
    # ======================================

    def _lock_records(
        self,
        session: Session,
        token_hash: str
    ):

        # Initial lookup determines ownership.
        # Do not acquire session locks yet.

        lookup = session.execute(
            select(
                AuthSession.user_id,
                AuthRefreshToken.session_id
            )
            .select_from(AuthRefreshToken)
            .join(
                AuthSession,
                AuthSession.id
                == AuthRefreshToken.session_id
            )
            .where(
                AuthRefreshToken.token_hash
                == token_hash
            )
        ).one_or_none()

        if lookup is None:

            raise self._invalid_token()

        # Lock order:
        # User -> AuthSession -> AuthRefreshToken
        #
        # Other authentication mutation services
        # must follow the same lock order.

        user = session.execute(
            select(User)
            .where(
                User.id == lookup.user_id
            )
            .with_for_update()
            .execution_options(
                populate_existing=True
            )
        ).scalar_one_or_none()

        if user is None:

            raise self._invalid_token()

        auth_session = session.execute(
            select(AuthSession)
            .where(
                AuthSession.id == lookup.session_id,
                AuthSession.user_id == user.id
            )
            .with_for_update()
            .execution_options(
                populate_existing=True
            )
        ).scalar_one_or_none()

        if auth_session is None:

            raise self._invalid_token()

        refresh_record = session.execute(
            select(AuthRefreshToken)
            .where(
                AuthRefreshToken.session_id
                == auth_session.id,
                AuthRefreshToken.token_hash
                == token_hash
            )
            .with_for_update()
            .execution_options(
                populate_existing=True
            )
        ).scalar_one_or_none()

        if refresh_record is None:

            raise self._invalid_token()

        return user, auth_session, refresh_record

    # ======================================
    # 5. ACCOUNT ELIGIBILITY
    # ======================================

    @staticmethod
    def _is_eligible(user: User) -> bool:

        return (
            user.is_active is True
            and user.email_verified_at is not None
            and user.phone_verified_at is not None
            and bool(user.phone_number)
            and PasswordService.is_supported_hash(
                user.password_hash
            )
        )

    # ======================================
    # 6. SESSION VALIDATION
    # ======================================

    def _validate_session(
        self,
        user,
        auth_session,
        refresh_record,
        now
    ):

        if not self._is_eligible(user):

            raise self._invalid_token()

        if (
            auth_session.revoked_at is not None
            or now < auth_session.created_at
            or now >= auth_session.expires_at
        ):

            raise self._invalid_token()

        if not (
            auth_session.created_at
            <= refresh_record.created_at
            <= now
            < refresh_record.expires_at
            <= auth_session.expires_at
        ):

            raise self._invalid_token()

    # ======================================
    # 7. ROTATE TOKENS
    # ======================================

    def rotate(
        self,
        refresh_token: str
    ) -> AuthSessionResult:

        token_hash = self._hash_refresh_token(
            refresh_token
        )

        replay_detected = False
        result = None

        with self._database.transaction() as session:

            (
                user,
                auth_session,
                refresh_record
            ) = self._lock_records(
                session,
                token_hash
            )

            # Read database time after obtaining
            # all required row locks.

            now = session.execute(
                text("SELECT clock_timestamp()")
            ).scalar_one()

            self._validate_session(
                user,
                auth_session,
                refresh_record,
                now
            )

            # ==================================
            # REPLAY DETECTION
            # ==================================

            if refresh_record.used_at is not None:

                # Reuse of an already consumed token
                # invalidates the entire session.

                auth_session.revoked_at = now

                session.flush()

                replay_detected = True

                # Do not raise an exception here.
                # Revocation must commit first.

            else:

                # ==================================
                # GENERATE REPLACEMENT CREDENTIALS
                # ==================================

                new_access_token = (
                    self._tokens.generate_token()
                )

                new_refresh_token = (
                    self._tokens.generate_token()
                )

                new_access_hash = (
                    self._tokens.hash_token(
                        new_access_token,
                        TokenPurpose.ACCESS
                    )
                )

                new_refresh_hash = (
                    self._tokens.hash_token(
                        new_refresh_token,
                        TokenPurpose.REFRESH
                    )
                )

                # Refreshing never extends the
                # session's absolute lifetime.

                access_expires_at = min(
                    now + timedelta(
                        seconds=(
                            self._settings
                            .access_token_lifetime_seconds
                        )
                    ),
                    auth_session.expires_at
                )

                # Consume the previous refresh token.
                # Retain its hash for replay detection.

                refresh_record.used_at = now

                session.flush()

                # The previous token must be consumed
                # before creating a new unused token.

                auth_session.access_token_hash = (
                    new_access_hash
                )

                auth_session.access_expires_at = (
                    access_expires_at
                )

                replacement = AuthRefreshToken(
                    id=uuid4(),
                    session_id=auth_session.id,
                    token_hash=new_refresh_hash,
                    created_at=now,
                    expires_at=auth_session.expires_at,
                    used_at=None
                )

                session.add(replacement)

                session.flush()

                result = AuthSessionResult(
                    user_id=user.id,
                    session_id=auth_session.id,
                    access_token=new_access_token,
                    refresh_token=new_refresh_token,
                    access_expires_at=access_expires_at,
                    session_expires_at=(
                        auth_session.expires_at
                    ),
                    remember_me=auth_session.remember_me
                )

        # ======================================
        # 8. RETURN ONLY AFTER COMMIT
        # ======================================

        if replay_detected:

            raise RefreshTokenReplayDetected(
                "Invalid or expired refresh token."
            )

        if result is None:

            raise RefreshTokenError(
                "Unable to rotate authentication tokens."
            )

        return result


# ==========================================
# 9. AUTOMATED SERVICE TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from datetime import datetime, timezone
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch

    from pydantic import SecretStr

    from sqlalchemy.dialects import postgresql


    class RefreshTokenServiceTests(unittest.TestCase):

        @classmethod
        def setUpClass(cls):

            cls.password_hash = (
                PasswordService().hash_password(
                    "Synthetic-Secure-Password-2026!"
                )
            )

        def setUp(self):

            self.database = MagicMock()

            self.settings = AuthSettings(
                otp_secret_key=SecretStr("a" * 64)
            )

            self.service = RefreshTokenService(
                self.database,
                self.settings
            )

            self.tokens = TokenService()

            self.transaction = (
                self.database.transaction.return_value
            )

            self.transaction.__exit__.return_value = False

            self.session = (
                self.transaction.__enter__.return_value
            )

            self.now = datetime(
                2026, 12, 6, 12, 0,
                tzinfo=timezone.utc
            )

            self.session.execute.return_value.scalar_one.return_value = (
                self.now
            )

            self.old_access_token = (
                self.tokens.generate_token()
            )

            self.old_refresh_token = (
                self.tokens.generate_token()
            )

            self.user = SimpleNamespace(
                id=uuid4(),
                is_active=True,
                email_verified_at=self.now,
                phone_verified_at=self.now,
                phone_number="+918123456789",
                password_hash=self.password_hash
            )

            self.auth_session = SimpleNamespace(
                id=uuid4(),
                user_id=self.user.id,
                access_token_hash=(
                    self.tokens.hash_token(
                        self.old_access_token,
                        TokenPurpose.ACCESS
                    )
                ),
                created_at=(
                    self.now - timedelta(hours=1)
                ),
                access_expires_at=(
                    self.now - timedelta(minutes=45)
                ),
                expires_at=(
                    self.now + timedelta(hours=23)
                ),
                revoked_at=None,
                remember_me=False
            )

            self.refresh_record = SimpleNamespace(
                id=uuid4(),
                session_id=self.auth_session.id,
                token_hash=(
                    self.tokens.hash_token(
                        self.old_refresh_token,
                        TokenPurpose.REFRESH
                    )
                ),
                created_at=self.auth_session.created_at,
                expires_at=self.auth_session.expires_at,
                used_at=None
            )

            lock_patch = patch.object(
                self.service,
                "_lock_records",
                return_value=(
                    self.user,
                    self.auth_session,
                    self.refresh_record
                )
            )

            self.lock_records = lock_patch.start()

            self.addCleanup(lock_patch.stop)

        def rotate(self):

            return self.service.rotate(
                self.old_refresh_token
            )

        # ==================================
        # SUCCESSFUL ROTATION
        # ==================================

        def test_successful_rotation(self):

            def check_insert(record):

                self.assertEqual(
                    self.refresh_record.used_at,
                    self.now
                )

                # Old token must be consumed and
                # flushed before replacement insert.

                self.assertEqual(
                    self.session.flush.call_count,
                    1
                )

            self.session.add.side_effect = check_insert

            result = self.rotate()

            replacement = (
                self.session.add.call_args.args[0]
            )

            self.assertIsInstance(
                replacement,
                AuthRefreshToken
            )

            self.assertEqual(
                result.session_id,
                self.auth_session.id
            )

            self.assertEqual(
                result.user_id,
                self.user.id
            )

            self.assertEqual(
                replacement.session_id,
                self.auth_session.id
            )

            self.assertNotEqual(
                result.access_token,
                self.old_access_token
            )

            self.assertNotEqual(
                result.refresh_token,
                self.old_refresh_token
            )

            self.assertTrue(
                self.tokens.verify_token(
                    result.access_token,
                    self.auth_session.access_token_hash,
                    TokenPurpose.ACCESS
                )
            )

            self.assertTrue(
                self.tokens.verify_token(
                    result.refresh_token,
                    replacement.token_hash,
                    TokenPurpose.REFRESH
                )
            )

            self.assertIsNone(replacement.used_at)

            self.assertEqual(
                result.access_expires_at,
                self.now + timedelta(minutes=15)
            )

            self.assertEqual(
                replacement.expires_at,
                self.auth_session.expires_at
            )

            self.assertNotIn(
                result.refresh_token,
                repr(result)
            )

            self.assertEqual(
                self.session.flush.call_count,
                2
            )

            self.transaction.__exit__.assert_called_once_with(
                None, None, None
            )

        # ==================================
        # ABSOLUTE SESSION EXPIRATION
        # ==================================

        def test_access_expiration_capped_by_session(self):

            self.auth_session.expires_at = (
                self.now + timedelta(seconds=30)
            )

            self.refresh_record.expires_at = (
                self.auth_session.expires_at
            )

            result = self.rotate()

            self.assertEqual(
                result.access_expires_at,
                self.auth_session.expires_at
            )

        def test_remember_me_lifetime_preserved(self):

            self.auth_session.remember_me = True

            original_expiration = (
                self.auth_session.created_at
                + timedelta(days=7)
            )

            self.auth_session.expires_at = (
                original_expiration
            )

            self.refresh_record.expires_at = (
                original_expiration
            )

            result = self.rotate()

            self.assertTrue(result.remember_me)

            self.assertEqual(
                result.session_expires_at,
                original_expiration
            )

            self.assertEqual(
                self.auth_session.expires_at,
                original_expiration
            )

        # ==================================
        # INVALID TOKEN PROTECTION
        # ==================================

        def test_malformed_tokens_rejected(self):

            for token in (
                None,
                "",
                "invalid",
                "A" * 64,
                "a" * 63,
                "a" * 65
            ):

                with self.assertRaises(
                    InvalidRefreshToken
                ):

                    self.service.rotate(token)

            self.database.transaction.assert_not_called()

        def test_unknown_token_rejected(self):

            self.lock_records.side_effect = (
                InvalidRefreshToken(
                    "Invalid or expired refresh token."
                )
            )

            with self.assertRaises(
                InvalidRefreshToken
            ):

                self.rotate()

            self.session.add.assert_not_called()

        def test_refresh_token_purpose_enforced(self):

            self.rotate()

            expected_hash = self.tokens.hash_token(
                self.old_refresh_token,
                TokenPurpose.REFRESH
            )

            self.lock_records.assert_called_once_with(
                self.session,
                expected_hash
            )

            self.assertNotEqual(
                expected_hash,
                self.tokens.hash_token(
                    self.old_refresh_token,
                    TokenPurpose.ACCESS
                )
            )

        # ==================================
        # SESSION ELIGIBILITY
        # ==================================

        def test_expired_credentials_rejected(self):

            original_session_expiration = (
                self.auth_session.expires_at
            )

            self.auth_session.expires_at = self.now

            self.refresh_record.expires_at = self.now

            with self.assertRaises(
                InvalidRefreshToken
            ):

                self.rotate()

            self.auth_session.expires_at = (
                original_session_expiration
            )

            # Session remains valid, but the
            # refresh credential has expired.

            with self.assertRaises(
                InvalidRefreshToken
            ):

                self.rotate()

            self.session.add.assert_not_called()

        def test_revoked_session_rejected(self):

            self.auth_session.revoked_at = self.now

            with self.assertRaises(
                InvalidRefreshToken
            ):

                self.rotate()

            self.session.add.assert_not_called()

        def test_inactive_account_rejected(self):

            self.user.is_active = False

            with self.assertRaises(
                InvalidRefreshToken
            ):

                self.rotate()

            self.session.add.assert_not_called()

        # ==================================
        # REPLAY DETECTION
        # ==================================

        def test_replay_revocation_commits_before_error(self):

            self.refresh_record.used_at = (
                self.now - timedelta(minutes=1)
            )

            original_hash = (
                self.auth_session.access_token_hash
            )

            with self.assertRaises(
                RefreshTokenReplayDetected
            ) as captured:

                self.rotate()

            self.assertEqual(
                str(captured.exception),
                "Invalid or expired refresh token."
            )

            self.assertEqual(
                self.auth_session.revoked_at,
                self.now
            )

            self.assertEqual(
                self.auth_session.access_token_hash,
                original_hash
            )

            self.session.add.assert_not_called()

            self.session.flush.assert_called_once()

            # No exception escaped the transaction.
            # Therefore the caller can safely commit
            # revocation before reporting replay.

            self.transaction.__exit__.assert_called_once_with(
                None, None, None
            )

        def test_replay_commit_failure_propagates(self):

            self.refresh_record.used_at = (
                self.now - timedelta(minutes=1)
            )

            self.transaction.__exit__.side_effect = (
                RuntimeError(
                    "Synthetic revocation commit failure"
                )
            )

            with self.assertRaises(RuntimeError):

                self.rotate()

            self.session.add.assert_not_called()

        # ==================================
        # TRANSACTION SAFETY
        # ==================================

        def test_replacement_insert_failure_propagates(self):

            self.session.flush.side_effect = [
                None,
                RuntimeError(
                    "Synthetic replacement insert failure"
                )
            ]

            with self.assertRaises(RuntimeError):

                self.rotate()

            self.assertIs(
                self.transaction.__exit__.call_args.args[0],
                RuntimeError
            )

        # ==================================
        # DATABASE LOCK ORDER
        # ==================================

        def test_database_lock_order(self):

            lookup = MagicMock()

            lookup.one_or_none.return_value = (
                SimpleNamespace(
                    user_id=self.user.id,
                    session_id=self.auth_session.id
                )
            )

            user_result = MagicMock()

            user_result.scalar_one_or_none.return_value = (
                self.user
            )

            session_result = MagicMock()

            session_result.scalar_one_or_none.return_value = (
                self.auth_session
            )

            refresh_result = MagicMock()

            refresh_result.scalar_one_or_none.return_value = (
                self.refresh_record
            )

            self.session.execute.side_effect = [
                lookup,
                user_result,
                session_result,
                refresh_result
            ]

            # Call the real method rather than
            # the patched test implementation.

            records = RefreshTokenService._lock_records(
                self.service,
                self.session,
                self.refresh_record.token_hash
            )

            self.assertEqual(
                records,
                (
                    self.user,
                    self.auth_session,
                    self.refresh_record
                )
            )

            statements = [
                str(
                    call.args[0].compile(
                        dialect=postgresql.dialect()
                    )
                )
                for call in (
                    self.session.execute.call_args_list
                )
            ]

            self.assertEqual(len(statements), 4)

            self.assertNotIn(
                "FOR UPDATE",
                statements[0]
            )

            expected_tables = (
                "docuflow.users",
                "docuflow.auth_sessions",
                "docuflow.auth_refresh_tokens"
            )

            for sql, table in zip(
                statements[1:],
                expected_tables
            ):

                self.assertIn(table, sql)

                self.assertIn("FOR UPDATE", sql)


    unittest.main(verbosity=2)