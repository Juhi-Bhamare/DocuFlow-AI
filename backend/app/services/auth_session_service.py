# DOCUFLOW AI - AUTHENTICATION SESSION SERVICE

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import text

from backend.app.db.model_registry import (
    AuthSession,
    AuthRefreshToken
)

from .database_connection import DatabaseConnection
from .auth_config import AuthSettings
from .login_credential_service import LoginCredentialService

from .token_service import (
    TokenService,
    TokenPurpose
)


# ==========================================
# 1. CUSTOM EXCEPTIONS
# ==========================================

class AuthSessionError(RuntimeError):
    """Authentication session operation failed."""


class AuthSessionValidationError(AuthSessionError):
    """Invalid session configuration or request."""


# ==========================================
# 2. SESSION ISSUANCE RESULT
# ==========================================

@dataclass(frozen=True)
class AuthSessionResult:

    user_id: UUID
    session_id: UUID

    access_expires_at: datetime
    session_expires_at: datetime

    remember_me: bool

    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)


# ==========================================
# 3. AUTHENTICATION SESSION SERVICE
# ==========================================

class AuthSessionService:

    def __init__(
        self,
        database: DatabaseConnection,
        settings: AuthSettings,
        credential_service: LoginCredentialService
    ):

        if not isinstance(settings, AuthSettings):

            raise AuthSessionValidationError(
                "Invalid authentication settings."
            )

        self._database = database
        self._settings = settings
        self._credentials = credential_service
        self._tokens = TokenService()

    # ======================================
    # 4. CALCULATE SESSION LIFETIME
    # ======================================

    def _calculate_expiration(
        self,
        now: datetime,
        remember_me: bool
    ) -> tuple[datetime, datetime]:

        if type(remember_me) is not bool:

            raise AuthSessionValidationError(
                "Invalid Remember Me value."
            )

        session_lifetime = (
            self._settings.remember_me_session_lifetime_seconds
            if remember_me
            else self._settings.standard_session_lifetime_seconds
        )

        session_expires_at = now + timedelta(
            seconds=session_lifetime
        )

        access_expires_at = min(
            now + timedelta(
                seconds=(
                    self._settings.access_token_lifetime_seconds
                )
            ),
            session_expires_at
        )

        return (
            access_expires_at,
            session_expires_at
        )

    # ======================================
    # 5. AUTHENTICATE AND CREATE SESSION
    # ======================================

    def login(
        self,
        *,
        email: str,
        password: str,
        client_ip: str,
        remember_me: bool = False
    ) -> AuthSessionResult:

        if type(remember_me) is not bool:

            raise AuthSessionValidationError(
                "Invalid Remember Me value."
            )

        # Verify credentials and enforce persistent
        # login rate limits before creating a session.

        proof = self._credentials.authenticate(
            email=email,
            password=password,
            client_ip=client_ip
        )

        # Generate independent opaque credentials.

        session_id = uuid4()
        refresh_token_id = uuid4()

        access_token = self._tokens.generate_token()
        refresh_token = self._tokens.generate_token()

        access_token_hash = self._tokens.hash_token(
            access_token,
            TokenPurpose.ACCESS
        )

        refresh_token_hash = self._tokens.hash_token(
            refresh_token,
            TokenPurpose.REFRESH
        )

        # Session creation and initial refresh token
        # creation must be atomic.

        with self._database.transaction() as session:

            # Revalidate the account under a row lock.
            # Reject changed passwords or disabled users.

            user = self._credentials.lock_verified_user(
                session,
                proof
            )

            user_id = user.id

            # Read the database clock after acquiring
            # the account lock.

            now = session.execute(
                text("SELECT clock_timestamp()")
            ).scalar_one()

            (
                access_expires_at,
                session_expires_at
            ) = self._calculate_expiration(
                now,
                remember_me
            )

            auth_session = AuthSession(
                id=session_id,
                user_id=user_id,
                access_token_hash=access_token_hash,
                access_expires_at=access_expires_at,
                expires_at=session_expires_at,
                remember_me=remember_me,
                created_at=now,
                revoked_at=None
            )

            session.add(auth_session)

            # Persist the parent session before
            # inserting its refresh token.

            session.flush()

            refresh_record = AuthRefreshToken(
                id=refresh_token_id,
                session_id=session_id,
                token_hash=refresh_token_hash,
                created_at=now,
                expires_at=session_expires_at,
                used_at=None
            )

            session.add(refresh_record)

            session.flush()

        # Return credentials only after both
        # database records have committed.

        return AuthSessionResult(
            user_id=user_id,
            session_id=session_id,
            access_token=access_token,
            refresh_token=refresh_token,
            access_expires_at=access_expires_at,
            session_expires_at=session_expires_at,
            remember_me=remember_me
        )


# ==========================================
# 6. AUTOMATED SESSION SERVICE TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from datetime import timezone
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from pydantic import SecretStr

    from .login_credential_service import (
        InvalidLoginCredentials
    )


    class AuthSessionServiceTests(unittest.TestCase):

        def setUp(self):

            self.database = MagicMock()
            self.credentials = MagicMock()

            self.settings = AuthSettings(
                otp_secret_key=SecretStr("a" * 64)
            )

            self.service = AuthSessionService(
                database=self.database,
                settings=self.settings,
                credential_service=self.credentials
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
                id=uuid4()
            )

            self.proof = SimpleNamespace(
                user_id=self.user.id
            )

            self.credentials.authenticate.return_value = (
                self.proof
            )

            self.credentials.lock_verified_user.return_value = (
                self.user
            )

        def login(self, **overrides):

            arguments = {
                "email": "customer@example.com",
                "password": "Synthetic-Secure-Password-2026!",
                "client_ip": "192.0.2.10",
                "remember_me": False
            }

            arguments.update(overrides)

            return self.service.login(**arguments)

        def stored_records(self):

            records = [
                call.args[0]
                for call in self.session.add.call_args_list
            ]

            self.assertEqual(len(records), 2)

            return records[0], records[1]

        # ==================================
        # SESSION CREATION
        # ==================================

        def test_successful_session_creation(self):

            result = self.login()

            auth_session, refresh = self.stored_records()

            self.assertIsInstance(
                auth_session,
                AuthSession
            )

            self.assertIsInstance(
                refresh,
                AuthRefreshToken
            )

            self.assertEqual(
                result.user_id,
                self.user.id
            )

            self.assertEqual(
                auth_session.id,
                result.session_id
            )

            self.assertEqual(
                auth_session.user_id,
                self.user.id
            )

            self.assertEqual(
                refresh.session_id,
                auth_session.id
            )

            self.assertIsNone(auth_session.revoked_at)
            self.assertIsNone(refresh.used_at)

            self.assertEqual(
                self.session.flush.call_count,
                2
            )

            self.transaction.__exit__.assert_called_once_with(
                None, None, None
            )

        # ==================================
        # TOKEN SECURITY
        # ==================================

        def test_tokens_are_protected(self):

            result = self.login()

            auth_session, refresh = self.stored_records()

            tokens = TokenService()

            self.assertTrue(
                tokens.is_valid_token(
                    result.access_token
                )
            )

            self.assertTrue(
                tokens.is_valid_token(
                    result.refresh_token
                )
            )

            self.assertNotEqual(
                result.access_token,
                result.refresh_token
            )

            self.assertNotEqual(
                auth_session.access_token_hash,
                result.access_token
            )

            self.assertNotEqual(
                refresh.token_hash,
                result.refresh_token
            )

            self.assertTrue(
                tokens.verify_token(
                    result.access_token,
                    auth_session.access_token_hash,
                    TokenPurpose.ACCESS
                )
            )

            self.assertTrue(
                tokens.verify_token(
                    result.refresh_token,
                    refresh.token_hash,
                    TokenPurpose.REFRESH
                )
            )

        def test_token_purpose_isolation(self):

            result = self.login()

            auth_session, refresh = self.stored_records()

            tokens = TokenService()

            self.assertFalse(
                tokens.verify_token(
                    result.refresh_token,
                    auth_session.access_token_hash,
                    TokenPurpose.ACCESS
                )
            )

            self.assertFalse(
                tokens.verify_token(
                    result.access_token,
                    refresh.token_hash,
                    TokenPurpose.REFRESH
                )
            )

        # ==================================
        # SESSION EXPIRATION
        # ==================================

        def test_standard_session_expiration(self):

            result = self.login()

            auth_session, refresh = self.stored_records()

            self.assertFalse(result.remember_me)
            self.assertFalse(auth_session.remember_me)

            self.assertEqual(
                result.access_expires_at,
                self.now + timedelta(minutes=15)
            )

            self.assertEqual(
                result.session_expires_at,
                self.now + timedelta(hours=24)
            )

            self.assertEqual(
                auth_session.expires_at,
                result.session_expires_at
            )

            self.assertEqual(
                refresh.expires_at,
                result.session_expires_at
            )

        def test_remember_me_session_expiration(self):

            result = self.login(
                remember_me=True
            )

            auth_session, refresh = self.stored_records()

            self.assertTrue(result.remember_me)
            self.assertTrue(auth_session.remember_me)

            self.assertEqual(
                result.session_expires_at,
                self.now + timedelta(days=7)
            )

            self.assertEqual(
                result.access_expires_at,
                self.now + timedelta(minutes=15)
            )

            self.assertEqual(
                refresh.expires_at,
                result.session_expires_at
            )

        def test_invalid_remember_me_value_rejected(self):

            for invalid_value in (
                "true",
                1,
                None,
                "false"
            ):

                with self.subTest(value=invalid_value):

                    with self.assertRaises(
                        AuthSessionValidationError
                    ):

                        self.login(
                            remember_me=invalid_value
                        )

            self.credentials.authenticate.assert_not_called()

            self.database.transaction.assert_not_called()

        # ==================================
        # CREDENTIAL REVALIDATION
        # ==================================

        def test_invalid_credentials_block_session(self):

            self.credentials.authenticate.side_effect = (
                InvalidLoginCredentials(
                    "Invalid email or password."
                )
            )

            with self.assertRaises(
                InvalidLoginCredentials
            ):

                self.login()

            self.database.transaction.assert_not_called()
            self.session.add.assert_not_called()

        def test_stale_credentials_block_session(self):

            self.credentials.lock_verified_user.side_effect = (
                InvalidLoginCredentials(
                    "Invalid email or password."
                )
            )

            with self.assertRaises(
                InvalidLoginCredentials
            ):

                self.login()

            self.session.add.assert_not_called()
            self.session.flush.assert_not_called()

        def test_user_revalidated_before_insert(self):

            def check_lock(session, proof):

                self.assertIs(
                    session,
                    self.session
                )

                self.assertIs(
                    proof,
                    self.proof
                )

                self.session.add.assert_not_called()

                return self.user

            self.credentials.lock_verified_user.side_effect = (
                check_lock
            )

            self.login()

            self.credentials.lock_verified_user.assert_called_once()

        # ==================================
        # TRANSACTION SAFETY
        # ==================================

        def test_commit_failure_does_not_return_tokens(self):

            self.transaction.__exit__.side_effect = (
                RuntimeError(
                    "Synthetic commit failure"
                )
            )

            with self.assertRaises(RuntimeError):

                self.login()

        def test_refresh_insert_failure_propagates(self):

            self.session.flush.side_effect = [
                None,
                RuntimeError(
                    "Synthetic refresh insert failure"
                )
            ]

            with self.assertRaises(RuntimeError):

                self.login()

            exception_type = (
                self.transaction.__exit__.call_args.args[0]
            )

            self.assertIs(
                exception_type,
                RuntimeError
            )

        # ==================================
        # SENSITIVE RESPONSE PROTECTION
        # ==================================

        def test_session_repr_hides_tokens(self):

            result = self.login()

            self.assertNotIn(
                result.access_token,
                repr(result)
            )

            self.assertNotIn(
                result.refresh_token,
                repr(result)
            )

            self.assertFalse(
                hasattr(result, "password_hash")
            )

        def test_independent_login_sessions(self):

            first = self.login()
            second = self.login()

            self.assertNotEqual(
                first.session_id,
                second.session_id
            )

            self.assertNotEqual(
                first.access_token,
                second.access_token
            )

            self.assertNotEqual(
                first.refresh_token,
                second.refresh_token
            )


    unittest.main(verbosity=2)