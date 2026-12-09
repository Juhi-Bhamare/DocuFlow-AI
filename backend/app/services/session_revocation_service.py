# DOCUFLOW AI - SESSION REVOCATION SERVICE

from sqlalchemy import select, update, text
from sqlalchemy.orm import Session

from backend.app.db.model_registry import (
    User,
    AuthSession,
    AuthRefreshToken
)

from .database_connection import DatabaseConnection
from .password_service import PasswordService
from .access_token_service import InvalidAccessToken

from .token_service import (
    TokenService,
    TokenPurpose,
    TokenValidationError
)


# ==========================================
# 1. SESSION REVOCATION SERVICE
# ==========================================

class SessionRevocationService:

    def __init__(
        self,
        database: DatabaseConnection
    ):

        self._database = database
        self._tokens = TokenService()

    # ======================================
    # 2. PROTECT SUPPLIED TOKEN
    # ======================================

    def _hash_token(
        self,
        token: str,
        purpose: TokenPurpose
    ) -> str | None:

        try:

            return self._tokens.hash_token(
                token,
                purpose
            )

        except TokenValidationError:

            return None

    # ======================================
    # 3. DATABASE CLOCK
    # ======================================

    @staticmethod
    def _database_time(session: Session):

        return session.execute(
            text("SELECT clock_timestamp()")
        ).scalar_one()

    # ======================================
    # 4. LOCK SESSION AND ASSOCIATED USER
    # ======================================

    def _lock_session(
        self,
        session: Session,
        token_hash: str,
        purpose: TokenPurpose
    ):

        # Identify the session without acquiring
        # locks in the wrong order.

        if purpose == TokenPurpose.ACCESS:

            statement = select(
                AuthSession.user_id,
                AuthSession.id.label("session_id")
            ).where(
                AuthSession.access_token_hash
                == token_hash
            )

        elif purpose == TokenPurpose.REFRESH:

            statement = (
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
            )

        else:

            return None

        lookup = session.execute(
            statement
        ).one_or_none()

        if lookup is None:

            return None

        # Maintain the same lock order as our
        # refresh token rotation service:
        #
        # User -> AuthSession -> AuthRefreshToken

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

            return None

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

            return None

        refresh_record = None

        # Revalidate the token after acquiring locks.

        if purpose == TokenPurpose.ACCESS:

            if auth_session.access_token_hash != token_hash:

                return None

        else:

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

                return None

        return (
            user,
            auth_session,
            refresh_record
        )

    # ======================================
    # 5. CHECK SESSION VALIDITY
    # ======================================

    @staticmethod
    def _session_is_valid(
        auth_session,
        now
    ) -> bool:

        return (
            auth_session.revoked_at is None
            and auth_session.created_at <= now
            and now < auth_session.expires_at
        )

    @staticmethod
    def _user_is_eligible(user: User) -> bool:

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
    # 6. LOGOUT CURRENT SESSION
    # ======================================

    def logout_current(
        self,
        refresh_token: str
    ) -> bool:

        token_hash = self._hash_token(
            refresh_token,
            TokenPurpose.REFRESH
        )

        if token_hash is None:

            return False

        with self._database.transaction() as session:

            records = self._lock_session(
                session,
                token_hash,
                TokenPurpose.REFRESH
            )

            if records is None:

                return False

            user, auth_session, refresh_record = records

            now = self._database_time(session)

            if not self._session_is_valid(
                auth_session,
                now
            ):

                return False

            if not (
                auth_session.created_at
                <= refresh_record.created_at
                <= now
                < refresh_record.expires_at
                <= auth_session.expires_at
            ):

                return False

            # Logout does not require a valid
            # access token.
            #
            # Even a previously consumed refresh
            # token may revoke its own session.
            # It cannot authorize another account.

            auth_session.revoked_at = now

            session.flush()

        return True

    # ======================================
    # 7. LOGOUT FROM ALL DEVICES
    # ======================================

    def logout_all(
        self,
        access_token: str
    ) -> int:

        token_hash = self._hash_token(
            access_token,
            TokenPurpose.ACCESS
        )

        if token_hash is None:

            raise InvalidAccessToken(
                "Invalid or expired access token."
            )

        with self._database.transaction() as session:

            records = self._lock_session(
                session,
                token_hash,
                TokenPurpose.ACCESS
            )

            if records is None:

                raise InvalidAccessToken(
                    "Invalid or expired access token."
                )

            user, auth_session, _ = records

            now = self._database_time(session)

            if (
                not self._user_is_eligible(user)
                or not self._session_is_valid(
                    auth_session,
                    now
                )
                or now >= auth_session.access_expires_at
            ):

                raise InvalidAccessToken(
                    "Invalid or expired access token."
                )

            # The locked user row prevents other
            # cooperating authentication services
            # from creating or rotating sessions
            # while revocation is in progress.

            statement = (
                update(AuthSession)
                .where(
                    AuthSession.user_id == user.id,
                    AuthSession.revoked_at.is_(None),
                    AuthSession.created_at <= now,
                    AuthSession.expires_at > now
                )
                .values(
                    revoked_at=now
                )
                .returning(AuthSession.id)
                .execution_options(
                    synchronize_session=False
                )
            )

            revoked_ids = session.execute(
                statement
            ).scalars().all()

            revoked_count = len(revoked_ids)

        # Return the number of sessions revoked
        # only after the transaction commits.

        return revoked_count


    def _require_active_session(self, session, access_token):
        token_hash = self._hash_token(access_token, TokenPurpose.ACCESS)
        records = None if token_hash is None else self._lock_session(
            session, token_hash, TokenPurpose.ACCESS
        )
        if records is None:
            raise InvalidAccessToken("Invalid or expired access token.")
        user, current, _ = records
        now = self._database_time(session)
        if (not self._user_is_eligible(user)
                or not self._session_is_valid(current, now)
                or now >= current.access_expires_at):
            raise InvalidAccessToken("Invalid or expired access token.")
        return user, current, now

    def list_active(self, access_token: str, *, limit: int = 50, offset: int = 0):
        if type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or not 0 <= offset <= 2147483647:
            raise ValueError("Invalid pagination.")
        with self._database.transaction() as session:
            user, current, now = self._require_active_session(session, access_token)
            rows = session.execute(
                select(AuthSession.id, AuthSession.created_at, AuthSession.expires_at, AuthSession.remember_me)
                .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None),
                       AuthSession.created_at <= now, AuthSession.expires_at > now)
                .order_by(AuthSession.created_at.desc(), AuthSession.id.desc())
                .limit(limit + 1).offset(offset)
            ).all()
            items = [dict(session_id=row.id, created_at=row.created_at,
                          expires_at=row.expires_at, remember_me=row.remember_me,
                          is_current=row.id == current.id) for row in rows[:limit]]
            return dict(items=items, limit=limit, offset=offset, has_more=len(rows) > limit)

    def revoke_selected(self, access_token: str, session_id):
        """Return None for inaccessible/inactive sessions; otherwise whether current."""
        with self._database.transaction() as session:
            user, current, now = self._require_active_session(session, access_token)
            target = session.execute(
                select(AuthSession).where(AuthSession.id == session_id,
                    AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None),
                    AuthSession.created_at <= now, AuthSession.expires_at > now)
                .with_for_update().execution_options(populate_existing=True)
            ).scalar_one_or_none()
            if target is None:
                return None
            target.revoked_at = now
            session.flush()
            return target.id == current.id

    def revoke_others(self, access_token: str) -> int:
        with self._database.transaction() as session:
            user, current, now = self._require_active_session(session, access_token)
            ids = session.execute(
                update(AuthSession).where(AuthSession.user_id == user.id,
                    AuthSession.id != current.id, AuthSession.revoked_at.is_(None),
                    AuthSession.created_at <= now, AuthSession.expires_at > now)
                .values(revoked_at=now).returning(AuthSession.id)
                .execution_options(synchronize_session=False)
            ).scalars().all()
            return len(ids)


# ==========================================
# 8. AUTOMATED SERVICE TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch
    from uuid import uuid4

    from sqlalchemy.dialects import postgresql


    class SessionRevocationServiceTests(
        unittest.TestCase
    ):

        @classmethod
        def setUpClass(cls):

            cls.password_hash = (
                PasswordService().hash_password(
                    "Synthetic-Secure-Password-2026!"
                )
            )

        def setUp(self):

            self.database = MagicMock()

            self.service = SessionRevocationService(
                self.database
            )

            self.tokens = TokenService()

            self.access_token = (
                self.tokens.generate_token()
            )

            self.refresh_token = (
                self.tokens.generate_token()
            )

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
                created_at=(
                    self.now - timedelta(hours=1)
                ),
                expires_at=(
                    self.now + timedelta(hours=23)
                ),
                access_expires_at=(
                    self.now + timedelta(minutes=10)
                ),
                revoked_at=None
            )

            self.refresh_record = SimpleNamespace(
                id=uuid4(),
                session_id=self.auth_session.id,
                created_at=self.auth_session.created_at,
                expires_at=self.auth_session.expires_at,
                used_at=None
            )

            lock_patch = patch.object(
                self.service,
                "_lock_session",
                return_value=(
                    self.user,
                    self.auth_session,
                    self.refresh_record
                )
            )

            self.lock_session = lock_patch.start()

            self.addCleanup(lock_patch.stop)

        # ==================================
        # CURRENT SESSION LOGOUT
        # ==================================

        def test_current_session_logout(self):

            result = self.service.logout_current(
                self.refresh_token
            )

            self.assertTrue(result)

            self.assertEqual(
                self.auth_session.revoked_at,
                self.now
            )

            self.session.flush.assert_called_once()

            self.transaction.__exit__.assert_called_once_with(
                None, None, None
            )

        def test_logout_with_expired_access_token(self):

            self.auth_session.access_expires_at = (
                self.now - timedelta(minutes=5)
            )

            result = self.service.logout_current(
                self.refresh_token
            )

            self.assertTrue(result)

            self.assertEqual(
                self.auth_session.revoked_at,
                self.now
            )

        def test_logout_is_idempotent(self):

            self.assertTrue(
                self.service.logout_current(
                    self.refresh_token
                )
            )

            self.assertFalse(
                self.service.logout_current(
                    self.refresh_token
                )
            )

            self.session.flush.assert_called_once()

        def test_unknown_refresh_token(self):

            self.lock_session.return_value = None

            self.assertFalse(
                self.service.logout_current(
                    self.refresh_token
                )
            )

            self.session.flush.assert_not_called()

        def test_malformed_refresh_tokens(self):

            for token in (
                "",
                None,
                "invalid-token",
                "a" * 63,
                "a" * 65
            ):

                self.assertFalse(
                    self.service.logout_current(token)
                )

            self.database.transaction.assert_not_called()

        def test_expired_session_logout(self):

            self.auth_session.expires_at = self.now

            self.assertFalse(
                self.service.logout_current(
                    self.refresh_token
                )
            )

            self.session.flush.assert_not_called()

        def test_expired_refresh_token_logout(self):

            self.refresh_record.expires_at = self.now

            self.assertFalse(
                self.service.logout_current(
                    self.refresh_token
                )
            )

            self.session.flush.assert_not_called()

        def test_consumed_refresh_token_can_revoke_session(self):

            self.refresh_record.used_at = (
                self.now - timedelta(minutes=5)
            )

            self.assertTrue(
                self.service.logout_current(
                    self.refresh_token
                )
            )

            self.assertEqual(
                self.auth_session.revoked_at,
                self.now
            )

        def test_logout_uses_refresh_token_hash(self):

            self.service.logout_current(
                self.refresh_token
            )

            expected_hash = self.tokens.hash_token(
                self.refresh_token,
                TokenPurpose.REFRESH
            )

            self.lock_session.assert_called_once_with(
                self.session,
                expected_hash,
                TokenPurpose.REFRESH
            )

        # ==================================
        # LOGOUT FROM ALL DEVICES
        # ==================================

        def test_logout_all_sessions(self):

            revoked_ids = [
                self.auth_session.id,
                uuid4(),
                uuid4()
            ]

            self.session.execute.return_value.scalars.return_value.all.return_value = (
                revoked_ids
            )

            count = self.service.logout_all(
                self.access_token
            )

            self.assertEqual(count, 3)

            statement = (
                self.session.execute.call_args.args[0]
            )

            compiled = statement.compile(
                dialect=postgresql.dialect()
            )

            sql = str(compiled)

            self.assertIn(
                "UPDATE docuflow.auth_sessions",
                sql
            )

            self.assertIn(
                "auth_sessions.user_id =",
                sql
            )

            self.assertIn(
                "auth_sessions.revoked_at IS NULL",
                sql
            )

            self.assertIn(
                self.user.id,
                compiled.params.values()
            )

            self.transaction.__exit__.assert_called_once_with(
                None, None, None
            )

        def test_logout_all_requires_valid_access_token(self):

            self.lock_session.return_value = None

            with self.assertRaises(InvalidAccessToken):

                self.service.logout_all(
                    self.access_token
                )

            self.session.execute.assert_not_called()

        def test_logout_all_rejects_malformed_token(self):

            with self.assertRaises(InvalidAccessToken):

                self.service.logout_all(
                    "invalid"
                )

            self.database.transaction.assert_not_called()

        def test_logout_all_rejects_expired_access_token(self):

            self.auth_session.access_expires_at = self.now

            with self.assertRaises(InvalidAccessToken):

                self.service.logout_all(
                    self.access_token
                )

        def test_logout_all_rejects_revoked_session(self):

            self.auth_session.revoked_at = self.now

            with self.assertRaises(InvalidAccessToken):

                self.service.logout_all(
                    self.access_token
                )

        def test_logout_all_rejects_inactive_user(self):

            self.user.is_active = False

            with self.assertRaises(InvalidAccessToken):

                self.service.logout_all(
                    self.access_token
                )

        def test_logout_all_uses_access_token_hash(self):

            self.session.execute.return_value.scalars.return_value.all.return_value = (
                [self.auth_session.id]
            )

            self.service.logout_all(
                self.access_token
            )

            expected_hash = self.tokens.hash_token(
                self.access_token,
                TokenPurpose.ACCESS
            )

            self.lock_session.assert_called_once_with(
                self.session,
                expected_hash,
                TokenPurpose.ACCESS
            )

        # ==================================
        # TRANSACTION SAFETY
        # ==================================

        def test_commit_failure_does_not_report_success(self):

            self.transaction.__exit__.side_effect = (
                RuntimeError(
                    "Synthetic revocation commit failure"
                )
            )

            with self.assertRaises(RuntimeError):

                self.service.logout_current(
                    self.refresh_token
                )

        def test_logout_all_commit_failure_propagates(self):

            self.session.execute.return_value.scalars.return_value.all.return_value = (
                [self.auth_session.id]
            )

            self.transaction.__exit__.side_effect = (
                RuntimeError(
                    "Synthetic revocation commit failure"
                )
            )

            with self.assertRaises(RuntimeError):

                self.service.logout_all(
                    self.access_token
                )

        def test_database_failure_propagates(self):

            self.session.flush.side_effect = (
                RuntimeError(
                    "Synthetic database failure"
                )
            )

            with self.assertRaises(RuntimeError):

                self.service.logout_current(
                    self.refresh_token
                )


    unittest.main(verbosity=2)
