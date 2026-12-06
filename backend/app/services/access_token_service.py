# DOCUFLOW AI - ACCESS TOKEN AUTHENTICATION SERVICE

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select, func

from backend.app.db.model_registry import (
    User,
    AuthSession
)

from .database_connection import DatabaseConnection

from .token_service import (
    TokenService,
    TokenPurpose,
    TokenValidationError
)


# ==========================================
# 1. CUSTOM EXCEPTIONS
# ==========================================

class AccessTokenError(RuntimeError):
    """Access token authentication failed."""


class InvalidAccessToken(AccessTokenError):
    """Invalid or unavailable authentication session."""


# ==========================================
# 2. AUTHENTICATED USER IDENTITY
# ==========================================

@dataclass(frozen=True)
class AuthenticatedPrincipal:

    user_id: UUID
    session_id: UUID

    access_expires_at: datetime
    session_expires_at: datetime


# ==========================================
# 3. ACCESS TOKEN SERVICE
# ==========================================

class AccessTokenService:

    def __init__(
        self,
        database: DatabaseConnection
    ):

        self._database = database

        self._tokens = TokenService()

    # ======================================
    # 4. GENERIC AUTHENTICATION ERROR
    # ======================================

    @staticmethod
    def _invalid_token():

        return InvalidAccessToken(
            "Invalid or expired access token."
        )

    # ======================================
    # 5. PROTECT SUPPLIED ACCESS TOKEN
    # ======================================

    def _hash_access_token(
        self,
        access_token: str
    ) -> str:

        try:

            return self._tokens.hash_token(
                access_token,
                TokenPurpose.ACCESS
            )

        except TokenValidationError:

            raise self._invalid_token() from None

    # ======================================
    # 6. BUILD AUTHENTICATION QUERY
    # ======================================

    @staticmethod
    def _build_authentication_query(
        token_hash: str
    ):

        # PostgreSQL supplies a consistent
        # timestamp for this SQL statement.

        now = func.statement_timestamp()

        statement = (
            select(
                AuthSession.user_id,
                AuthSession.id.label("session_id"),
                AuthSession.access_expires_at,
                AuthSession.expires_at.label(
                    "session_expires_at"
                )
            )
            .select_from(AuthSession)
            .join(
                User,
                User.id == AuthSession.user_id
            )
            .where(
                AuthSession.access_token_hash == token_hash,

                AuthSession.revoked_at.is_(None),

                AuthSession.created_at <= now,

                AuthSession.access_expires_at > now,

                AuthSession.expires_at > now,

                User.is_active.is_(True),

                User.email_verified_at.is_not(None),

                User.phone_verified_at.is_not(None),

                User.phone_number.is_not(None),

                User.password_hash.is_not(None)
            )
        )

        return statement

    # ======================================
    # 7. AUTHENTICATE ACCESS TOKEN
    # ======================================

    def authenticate(
        self,
        access_token: str
    ) -> AuthenticatedPrincipal:

        # Malformed tokens are rejected before
        # attempting any database lookup.

        token_hash = self._hash_access_token(
            access_token
        )

        statement = self._build_authentication_query(
            token_hash
        )

        with self._database.transaction() as session:

            record = session.execute(
                statement
            ).one_or_none()

            if record is None:

                raise self._invalid_token()

            principal = AuthenticatedPrincipal(
                user_id=record.user_id,
                session_id=record.session_id,
                access_expires_at=(
                    record.access_expires_at
                ),
                session_expires_at=(
                    record.session_expires_at
                )
            )

        # Return only the authenticated identity.
        #
        # Never return token hashes, passwords
        # or database model objects.

        return principal


# ==========================================
# 8. AUTOMATED ACCESS TOKEN TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from datetime import timedelta, timezone
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from uuid import uuid4

    from sqlalchemy.dialects import postgresql


    class AccessTokenServiceTests(unittest.TestCase):

        def setUp(self):

            self.database = MagicMock()

            self.service = AccessTokenService(
                self.database
            )

            self.tokens = TokenService()

            self.access_token = (
                self.tokens.generate_token()
            )

            self.transaction = (
                self.database.transaction.return_value
            )

            self.transaction.__exit__.return_value = False

            self.session = (
                self.transaction.__enter__.return_value
            )

            self.now = datetime.now(timezone.utc)

            self.record = SimpleNamespace(
                user_id=uuid4(),
                session_id=uuid4(),
                access_expires_at=(
                    self.now + timedelta(minutes=15)
                ),
                session_expires_at=(
                    self.now + timedelta(hours=24)
                )
            )

            self.session.execute.return_value.one_or_none.return_value = (
                self.record
            )

        def authenticate(self, token=None):

            return self.service.authenticate(
                self.access_token
                if token is None
                else token
            )

        def compiled_query(self):

            statement = (
                self.session.execute.call_args.args[0]
            )

            return statement.compile(
                dialect=postgresql.dialect()
            )

        # ==================================
        # AUTHENTICATION TESTS
        # ==================================

        def test_valid_access_token(self):

            result = self.authenticate()

            self.assertIsInstance(
                result,
                AuthenticatedPrincipal
            )

            self.assertEqual(
                result.user_id,
                self.record.user_id
            )

            self.assertEqual(
                result.session_id,
                self.record.session_id
            )

            self.assertEqual(
                result.access_expires_at,
                self.record.access_expires_at
            )

            self.assertEqual(
                result.session_expires_at,
                self.record.session_expires_at
            )

        def test_unknown_access_token_rejected(self):

            self.session.execute.return_value.one_or_none.return_value = (
                None
            )

            with self.assertRaises(
                InvalidAccessToken
            ) as captured:

                self.authenticate()

            self.assertEqual(
                str(captured.exception),
                "Invalid or expired access token."
            )

        def test_malformed_tokens_rejected(self):

            invalid_tokens = (
                "",
                "invalid",
                "a" * 63,
                "a" * 65,
                "A" * 64,
                "g" * 64,
                123456,
                None
            )

            for token in invalid_tokens:

                with self.subTest(token=token):

                    with self.assertRaises(
                        InvalidAccessToken
                    ):

                        self.service.authenticate(token)

            self.database.transaction.assert_not_called()

        # ==================================
        # TOKEN PROTECTION TESTS
        # ==================================

        def test_only_token_hash_used_in_query(self):

            self.authenticate()

            compiled = self.compiled_query()

            parameters = list(
                compiled.params.values()
            )

            expected_hash = self.tokens.hash_token(
                self.access_token,
                TokenPurpose.ACCESS
            )

            self.assertIn(
                expected_hash,
                parameters
            )

            self.assertNotIn(
                self.access_token,
                parameters
            )

        def test_access_token_purpose_enforced(self):

            self.authenticate()

            compiled = self.compiled_query()

            parameters = list(
                compiled.params.values()
            )

            refresh_hash = self.tokens.hash_token(
                self.access_token,
                TokenPurpose.REFRESH
            )

            registration_hash = self.tokens.hash_token(
                self.access_token,
                TokenPurpose.REGISTRATION
            )

            self.assertNotIn(
                refresh_hash,
                parameters
            )

            self.assertNotIn(
                registration_hash,
                parameters
            )

        # ==================================
        # SESSION ELIGIBILITY QUERY TESTS
        # ==================================

        def test_revoked_sessions_excluded(self):

            self.authenticate()

            sql = str(self.compiled_query())

            self.assertIn(
                "auth_sessions.revoked_at IS NULL",
                sql
            )

        def test_expired_access_tokens_excluded(self):

            self.authenticate()

            sql = str(self.compiled_query())

            self.assertIn(
                "auth_sessions.access_expires_at > "
                "statement_timestamp()",
                sql
            )

        def test_expired_sessions_excluded(self):

            self.authenticate()

            sql = str(self.compiled_query())

            self.assertIn(
                "auth_sessions.expires_at > "
                "statement_timestamp()",
                sql
            )

        def test_future_sessions_excluded(self):

            self.authenticate()

            sql = str(self.compiled_query())

            self.assertIn(
                "auth_sessions.created_at <= "
                "statement_timestamp()",
                sql
            )

        # ==================================
        # ACCOUNT ELIGIBILITY QUERY TESTS
        # ==================================

        def test_inactive_accounts_excluded(self):

            self.authenticate()

            sql = str(self.compiled_query())

            self.assertIn(
                "users.is_active IS true",
                sql
            )

        def test_unverified_accounts_excluded(self):

            self.authenticate()

            sql = str(self.compiled_query())

            self.assertIn(
                "users.email_verified_at IS NOT NULL",
                sql
            )

            self.assertIn(
                "users.phone_verified_at IS NOT NULL",
                sql
            )

        def test_required_account_credentials(self):

            self.authenticate()

            sql = str(self.compiled_query())

            self.assertIn(
                "users.phone_number IS NOT NULL",
                sql
            )

            self.assertIn(
                "users.password_hash IS NOT NULL",
                sql
            )

        def test_session_joined_to_correct_user(self):

            self.authenticate()

            sql = str(self.compiled_query())

            self.assertIn(
                "JOIN docuflow.users",
                sql
            )

            self.assertIn(
                "users.id = docuflow.auth_sessions.user_id",
                sql
            )

        # ==================================
        # RESPONSE SECURITY TESTS
        # ==================================

        def test_principal_excludes_sensitive_values(self):

            result = self.authenticate()

            for attribute in (
                "access_token",
                "access_token_hash",
                "refresh_token",
                "password_hash",
                "password",
                "email",
                "phone_number"
            ):

                self.assertFalse(
                    hasattr(result, attribute)
                )

            self.assertNotIn(
                self.access_token,
                repr(result)
            )

        def test_authentication_does_not_modify_database(self):

            self.authenticate()

            self.session.add.assert_not_called()

            self.session.delete.assert_not_called()

            self.session.flush.assert_not_called()

        def test_database_failure_does_not_authenticate(self):

            self.session.execute.side_effect = (
                RuntimeError(
                    "Synthetic database failure"
                )
            )

            with self.assertRaises(RuntimeError):

                self.authenticate()

        def test_invalid_token_error_hides_credentials(self):

            invalid_token = "PRIVATE_INVALID_TOKEN"

            with self.assertRaises(
                InvalidAccessToken
            ) as captured:

                self.authenticate(invalid_token)

            self.assertNotIn(
                invalid_token,
                str(captured.exception)
            )


    unittest.main(verbosity=2)