# DOCUFLOW AI - AUTHENTICATED USER PROFILE SERVICE

from dataclasses import dataclass, field
from datetime import datetime

from uuid import UUID

from sqlalchemy import select, func

from backend.app.db.model_registry import (
    User,
    AuthSession
)

from .database_connection import DatabaseConnection

from .access_token_service import (
    AuthenticatedPrincipal,
    InvalidAccessToken,
    AccessTokenService
)

from .token_service import TokenService, TokenPurpose
from .pending_registration_service import normalize_full_name


# ==========================================
# 1. USER PROFILE RESULT
# ==========================================

@dataclass(frozen=True)
class UserProfileResult:

    user_id: UUID

    full_name: str

    email: str = field(repr=False)

    phone_number: str = field(repr=False)

    email_verified: bool

    phone_verified: bool

    is_active: bool

    created_at: datetime

    updated_at: datetime


# ==========================================
# 2. USER PROFILE SERVICE
# ==========================================

class UserProfileService:

    def __init__(
        self,
        database: DatabaseConnection
    ):

        self._database = database

    # ======================================
    # 3. GENERIC AUTHENTICATION ERROR
    # ======================================

    @staticmethod
    def _invalid_session():

        return InvalidAccessToken(
            "Invalid or expired authentication session."
        )

    # ======================================
    # 4. BUILD PROFILE RETRIEVAL QUERY
    # ======================================

    @staticmethod
    def _build_profile_query(
        principal: AuthenticatedPrincipal
    ):

        now = func.statement_timestamp()

        statement = (
            select(
                User.id.label("user_id"),
                User.full_name,
                User.email,
                User.phone_number,

                User.email_verified_at.is_not(
                    None
                ).label("email_verified"),

                User.phone_verified_at.is_not(
                    None
                ).label("phone_verified"),

                User.is_active,
                User.created_at,
                User.updated_at
            )
            .select_from(User)
            .join(
                AuthSession,
                AuthSession.user_id == User.id
            )
            .where(
                User.id == principal.user_id,

                AuthSession.id == principal.session_id,

                AuthSession.revoked_at.is_(None),

                AuthSession.created_at <= now,

                AuthSession.access_expires_at > now,

                AuthSession.expires_at > now,

                AuthSession.access_expires_at
                == principal.access_expires_at,

                AuthSession.expires_at
                == principal.session_expires_at,

                User.is_active.is_(True),

                User.full_name.is_not(None),

                User.email_verified_at.is_not(None),

                User.phone_verified_at.is_not(None),

                User.phone_number.is_not(None),

                User.password_hash.is_not(None)
            )
        )

        return statement

    # ======================================
    # 5. RETRIEVE AUTHENTICATED USER PROFILE
    # ======================================

    def get_profile(
        self,
        principal: AuthenticatedPrincipal
    ) -> UserProfileResult:

        # Accept only the internal authenticated
        # principal supplied by the authentication
        # dependency.

        if not isinstance(
            principal,
            AuthenticatedPrincipal
        ):

            raise self._invalid_session()

        statement = self._build_profile_query(
            principal
        )

        with self._database.transaction() as session:

            record = session.execute(
                statement
            ).one_or_none()

            if record is None:

                raise self._invalid_session()

            result = UserProfileResult(
                user_id=record.user_id,
                full_name=record.full_name,
                email=record.email,
                phone_number=record.phone_number,
                email_verified=record.email_verified,
                phone_verified=record.phone_verified,
                is_active=record.is_active,
                created_at=record.created_at,
                updated_at=record.updated_at
            )

        # Return only explicitly permitted profile
        # fields, never database model objects,
        # password hashes or authentication tokens.

        return result


    # ======================================
    # 6. UPDATE AUTHENTICATED USER PROFILE
    # ======================================

    def update_profile(
        self,
        *,
        access_token: str,
        full_name: str
    ) -> UserProfileResult:

        principal = AccessTokenService(
            self._database
        ).authenticate(access_token)

        token_hash = TokenService().hash_token(
            access_token, TokenPurpose.ACCESS
        )
        normalized_name = normalize_full_name(full_name)

        with self._database.transaction() as session:

            # Match the lock order used by refresh and revocation.
            user = session.execute(
                select(User)
                .where(User.id == principal.user_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            ).scalar_one_or_none()

            if (
                user is None
                or user.id != principal.user_id
                or not user.is_active
                or not user.full_name
                or not user.password_hash
                or not user.phone_number
                or user.email_verified_at is None
                or user.phone_verified_at is None
            ):
                raise self._invalid_session()

            record = session.execute(
                select(AuthSession)
                .where(
                    AuthSession.id == principal.session_id,
                    AuthSession.user_id == user.id
                )
                .with_for_update()
                .execution_options(populate_existing=True)
            ).scalar_one_or_none()

            if record is None:
                raise self._invalid_session()

            # Use database time after both locks have been acquired.
            now = session.execute(
                select(func.clock_timestamp())
            ).scalar_one()

            if (
                record.id != principal.session_id
                or record.user_id != user.id
                or record.revoked_at is not None
                or record.access_token_hash != token_hash
                or record.access_expires_at != principal.access_expires_at
                or record.expires_at != principal.session_expires_at
                or not (
                    record.created_at <= now
                    < record.access_expires_at <= record.expires_at
                )
            ):
                raise self._invalid_session()

            # A normalized no-op does not change the audit timestamp.
            if user.full_name != normalized_name:
                user.full_name = normalized_name
                user.updated_at = now
                session.flush()

            result = UserProfileResult(
                user_id=user.id,
                full_name=user.full_name,
                email=user.email,
                phone_number=user.phone_number,
                email_verified=user.email_verified_at is not None,
                phone_verified=user.phone_verified_at is not None,
                is_active=user.is_active,
                created_at=user.created_at,
                updated_at=user.updated_at
            )

        return result


# ==========================================
# 7. AUTOMATED USER PROFILE SERVICE TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from dataclasses import FrozenInstanceError
    from datetime import timedelta, timezone
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch
    from .pending_registration_service import RegistrationValidationError
    from uuid import uuid4

    from sqlalchemy.dialects import postgresql

    from backend.app.schemas.user_profile import (
        UserProfileResponse
    )


    class UserProfileServiceTests(
        unittest.TestCase
    ):

        def setUp(self):

            self.database = MagicMock()

            self.service = UserProfileService(
                self.database
            )

            self.transaction = (
                self.database.transaction.return_value
            )

            self.transaction.__exit__.return_value = (
                False
            )

            self.session = (
                self.transaction.__enter__.return_value
            )

            self.now = datetime.now(
                timezone.utc
            )

            self.user_id = uuid4()

            self.session_id = uuid4()

            self.principal = AuthenticatedPrincipal(
                user_id=self.user_id,
                session_id=self.session_id,

                access_expires_at=(
                    self.now + timedelta(minutes=15)
                ),

                session_expires_at=(
                    self.now + timedelta(hours=24)
                )
            )

            self.record = SimpleNamespace(
                user_id=self.user_id,
                full_name="Synthetic Test User",
                email="customer@example.com",
                phone_number="+918123456789",
                email_verified=True,
                phone_verified=True,
                is_active=True,
                created_at=self.now,
                updated_at=self.now
            )

            self.session.execute.return_value.one_or_none.return_value = (
                self.record
            )

        def get_profile(self):

            return self.service.get_profile(
                self.principal
            )

        def compiled_query(self):

            statement = (
                self.session.execute.call_args.args[0]
            )

            return statement.compile(
                dialect=postgresql.dialect()
            )

        # ==================================
        # PROFILE RETRIEVAL
        # ==================================

        def test_valid_profile_retrieval(self):

            result = self.get_profile()

            self.assertIsInstance(
                result,
                UserProfileResult
            )

            self.assertEqual(
                result.user_id,
                self.user_id
            )

            self.assertEqual(
                result.full_name,
                self.record.full_name
            )

            self.assertEqual(
                result.email,
                self.record.email
            )

            self.assertEqual(
                result.phone_number,
                self.record.phone_number
            )

            self.assertTrue(
                result.email_verified
            )

            self.assertTrue(
                result.phone_verified
            )

            self.assertTrue(
                result.is_active
            )

        def test_profile_timestamps_preserved(self):

            result = self.get_profile()

            self.assertEqual(
                result.created_at,
                self.record.created_at
            )

            self.assertEqual(
                result.updated_at,
                self.record.updated_at
            )

        def test_missing_profile_rejected(self):

            self.session.execute.return_value.one_or_none.return_value = (
                None
            )

            with self.assertRaises(
                InvalidAccessToken
            ):

                self.get_profile()

        def test_invalid_principal_rejected(self):

            invalid_principals = (
                None,
                self.user_id,
                str(self.user_id),
                {},
                object()
            )

            for principal in invalid_principals:

                with self.subTest(
                    principal_type=type(principal).__name__
                ):

                    with self.assertRaises(
                        InvalidAccessToken
                    ):

                        self.service.get_profile(
                            principal
                        )

            self.database.transaction.assert_not_called()

        # ==================================
        # ACCOUNT OWNERSHIP
        # ==================================

        def test_authenticated_user_id_used(self):

            self.get_profile()

            compiled = self.compiled_query()

            parameters = list(
                compiled.params.values()
            )

            self.assertIn(
                self.user_id,
                parameters
            )

        def test_authenticated_session_id_used(self):

            self.get_profile()

            compiled = self.compiled_query()

            parameters = list(
                compiled.params.values()
            )

            self.assertIn(
                self.session_id,
                parameters
            )

        def test_correct_user_session_join(self):

            self.get_profile()

            sql = str(
                self.compiled_query()
            )

            self.assertIn(
                "JOIN docuflow.auth_sessions",
                sql
            )

            self.assertIn(
                "auth_sessions.user_id = docuflow.users.id",
                sql
            )

        # ==================================
        # SESSION ELIGIBILITY
        # ==================================

        def test_revoked_sessions_excluded(self):

            self.get_profile()

            sql = str(
                self.compiled_query()
            )

            self.assertIn(
                "auth_sessions.revoked_at IS NULL",
                sql
            )

        def test_expired_access_tokens_excluded(self):

            self.get_profile()

            sql = str(
                self.compiled_query()
            )

            self.assertIn(
                "auth_sessions.access_expires_at > "
                "statement_timestamp()",
                sql
            )

        def test_expired_sessions_excluded(self):

            self.get_profile()

            sql = str(
                self.compiled_query()
            )

            self.assertIn(
                "auth_sessions.expires_at > "
                "statement_timestamp()",
                sql
            )

        def test_future_sessions_excluded(self):

            self.get_profile()

            sql = str(
                self.compiled_query()
            )

            self.assertIn(
                "auth_sessions.created_at <= "
                "statement_timestamp()",
                sql
            )

        def test_principal_expiration_revalidated(self):

            self.get_profile()

            parameters = list(
                self.compiled_query().params.values()
            )

            self.assertIn(
                self.principal.access_expires_at,
                parameters
            )

            self.assertIn(
                self.principal.session_expires_at,
                parameters
            )

        # ==================================
        # ACCOUNT ELIGIBILITY
        # ==================================

        def test_inactive_accounts_excluded(self):

            self.get_profile()

            sql = str(
                self.compiled_query()
            )

            self.assertIn(
                "users.is_active IS true",
                sql
            )

        def test_unverified_accounts_excluded(self):

            self.get_profile()

            sql = str(
                self.compiled_query()
            )

            self.assertIn(
                "users.email_verified_at IS NOT NULL",
                sql
            )

            self.assertIn(
                "users.phone_verified_at IS NOT NULL",
                sql
            )

        def test_incomplete_accounts_excluded(self):

            self.get_profile()

            sql = str(
                self.compiled_query()
            )

            self.assertIn(
                "users.full_name IS NOT NULL",
                sql
            )

            self.assertIn(
                "users.phone_number IS NOT NULL",
                sql
            )

            self.assertIn(
                "users.password_hash IS NOT NULL",
                sql
            )

        # ==================================
        # SENSITIVE FIELD PROTECTION
        # ==================================

        def test_only_public_columns_selected(self):

            self.get_profile()

            statement = (
                self.session.execute.call_args.args[0]
            )

            selected_columns = {
                column.key
                for column in statement.selected_columns
            }

            self.assertEqual(
                selected_columns,
                {
                    "user_id",
                    "full_name",
                    "email",
                    "phone_number",
                    "email_verified",
                    "phone_verified",
                    "is_active",
                    "created_at",
                    "updated_at"
                }
            )

        def test_sensitive_credentials_excluded(self):

            result = self.get_profile()

            private_fields = (
                "password",
                "password_hash",
                "access_token",
                "refresh_token",
                "access_token_hash",
                "refresh_token_hash",
                "otp_digest",
                "session_id"
            )

            for field_name in private_fields:

                self.assertFalse(
                    hasattr(
                        result,
                        field_name
                    )
                )

        def test_contact_information_hidden_in_repr(self):

            result = self.get_profile()

            representation = repr(result)

            self.assertNotIn(
                self.record.email,
                representation
            )

            self.assertNotIn(
                self.record.phone_number,
                representation
            )

        def test_profile_result_is_immutable(self):

            result = self.get_profile()

            with self.assertRaises(
                FrozenInstanceError
            ):

                result.is_active = False

        def test_profile_response_schema_compatibility(self):

            result = self.get_profile()

            response = UserProfileResponse(
                user_id=result.user_id,
                full_name=result.full_name,
                email=result.email,
                phone_number=result.phone_number,
                email_verified=result.email_verified,
                phone_verified=result.phone_verified,
                is_active=result.is_active,
                created_at=result.created_at,
                updated_at=result.updated_at
            )

            self.assertEqual(
                response.user_id,
                self.user_id
            )

            self.assertEqual(
                len(response.model_dump()),
                9
            )

        # ==================================
        # DATABASE TRANSACTION SAFETY
        # ==================================

        def test_profile_retrieval_does_not_modify_database(self):

            self.get_profile()

            self.session.add.assert_not_called()

            self.session.delete.assert_not_called()

            self.session.flush.assert_not_called()

        def test_database_failure_propagates(self):

            self.session.execute.side_effect = (
                RuntimeError(
                    "Synthetic database failure."
                )
            )

            with self.assertRaises(
                RuntimeError
            ):

                self.get_profile()

        def test_transaction_failure_does_not_return_profile(self):

            self.transaction.__exit__.side_effect = (
                RuntimeError(
                    "Synthetic transaction failure."
                )
            )

            with self.assertRaises(
                RuntimeError
            ):

                self.get_profile()


    class UserProfileUpdateServiceTests(unittest.TestCase):

        def setUp(self):
            self.database = MagicMock()
            self.service = UserProfileService(self.database)
            self.transaction = self.database.transaction.return_value
            self.transaction.__exit__.return_value = False
            self.session = self.transaction.__enter__.return_value
            self.now = datetime.now(timezone.utc)
            self.old_time = self.now - timedelta(days=1)
            self.token = TokenService().generate_token()
            self.principal = AuthenticatedPrincipal(
                user_id=uuid4(), session_id=uuid4(),
                access_expires_at=self.now + timedelta(minutes=15),
                session_expires_at=self.now + timedelta(hours=24)
            )
            self.user = SimpleNamespace(
                id=self.principal.user_id, full_name="Original User",
                email="customer@example.com", phone_number="+918123456789",
                password_hash="synthetic-hash", is_active=True,
                email_verified_at=self.old_time,
                phone_verified_at=self.old_time,
                created_at=self.old_time, updated_at=self.old_time
            )
            self.record = SimpleNamespace(
                id=self.principal.session_id, user_id=self.user.id,
                access_token_hash=TokenService().hash_token(
                    self.token, TokenPurpose.ACCESS
                ),
                created_at=self.old_time,
                access_expires_at=self.principal.access_expires_at,
                expires_at=self.principal.session_expires_at,
                revoked_at=None
            )
            self.session.execute.return_value.scalar_one_or_none.side_effect = [
                self.user, self.record
            ]
            self.session.execute.return_value.scalar_one.return_value = self.now
            patcher = patch.object(
                AccessTokenService, "authenticate", return_value=self.principal
            )
            self.authenticate = patcher.start()
            self.addCleanup(patcher.stop)

        def update(self, name="  Updated   User  "):
            return self.service.update_profile(
                access_token=self.token, full_name=name
            )

        def test_normalized_update_preserves_other_fields(self):
            before = vars(self.user).copy()
            session_before = vars(self.record).copy()
            result = self.update()
            self.assertEqual(result.full_name, "Updated User")
            self.assertEqual(result.updated_at, self.now)
            self.assertEqual(result.user_id, self.user.id)
            self.assertEqual(vars(self.user), {
                **before, "full_name": "Updated User", "updated_at": self.now
            })
            self.assertEqual(vars(self.record), session_before)
            self.session.flush.assert_called_once()
            self.authenticate.assert_called_once_with(self.token)
            self.transaction.__exit__.assert_called_once_with(None, None, None)

        def test_unicode_normalization(self):
            self.assertEqual(self.update("Jose\u0301 García").full_name, "José García")

        def test_noop_preserves_timestamp(self):
            result = self.update(" Original  User ")
            self.assertEqual(result.updated_at, self.old_time)
            self.session.flush.assert_not_called()

        def test_invalid_names_rejected_before_write_transaction(self):
            for name in ("", "   ", "123", "a" * 121, "A\x00B", "A\u200bB"):
                with self.subTest(name=repr(name)):
                    with self.assertRaises(RegistrationValidationError):
                        self.update(name)
            self.database.transaction.assert_not_called()

        def test_invalid_access_rejected(self):
            self.authenticate.side_effect = InvalidAccessToken("Invalid token")
            with self.assertRaises(InvalidAccessToken):
                self.update()
            self.database.transaction.assert_not_called()

        def test_missing_user_rejected(self):
            self.session.execute.return_value.scalar_one_or_none.side_effect = [None]
            with self.assertRaises(InvalidAccessToken):
                self.update()
            self.session.flush.assert_not_called()

        def test_inactive_user_rejected(self):
            self.user.is_active = False
            with self.assertRaises(InvalidAccessToken):
                self.update()
            self.session.flush.assert_not_called()

        def test_unverified_user_rejected(self):
            self.user.email_verified_at = None
            with self.assertRaises(InvalidAccessToken):
                self.update()
            self.session.flush.assert_not_called()

        def test_missing_session_rejected(self):
            self.session.execute.return_value.scalar_one_or_none.side_effect = [self.user, None]
            with self.assertRaises(InvalidAccessToken):
                self.update()
            self.session.flush.assert_not_called()

        def test_cross_account_session_rejected(self):
            self.record.user_id = uuid4()
            with self.assertRaises(InvalidAccessToken):
                self.update()
            self.session.flush.assert_not_called()

        def test_revoked_session_rejected(self):
            self.record.revoked_at = self.now
            with self.assertRaises(InvalidAccessToken):
                self.update()
            self.session.flush.assert_not_called()

        def test_expired_session_rejected(self):
            self.session.execute.return_value.scalar_one.return_value = self.principal.access_expires_at
            with self.assertRaises(InvalidAccessToken):
                self.update()
            self.session.flush.assert_not_called()

        def test_replaced_access_token_rejected(self):
            self.record.access_token_hash = TokenService().hash_token(
                TokenService().generate_token(), TokenPurpose.ACCESS
            )
            with self.assertRaises(InvalidAccessToken):
                self.update()
            self.session.flush.assert_not_called()

        def test_stale_principal_rejected(self):
            self.record.access_expires_at += timedelta(seconds=1)
            with self.assertRaises(InvalidAccessToken):
                self.update()
            self.session.flush.assert_not_called()

        def test_lock_order_and_owner_scope(self):
            self.update()
            statements = [call.args[0].compile(dialect=postgresql.dialect())
                          for call in self.session.execute.call_args_list]
            self.assertEqual(len(statements), 3)
            self.assertIn("FROM docuflow.users", str(statements[0]))
            self.assertIn("FOR UPDATE", str(statements[0]))
            self.assertIn(self.user.id, statements[0].params.values())
            self.assertIn("FROM docuflow.auth_sessions", str(statements[1]))
            self.assertIn("FOR UPDATE", str(statements[1]))
            self.assertIn(self.user.id, statements[1].params.values())
            self.assertIn(self.record.id, statements[1].params.values())
            self.assertIn("clock_timestamp()", str(statements[2]))

        def test_commit_failure_propagates(self):
            self.transaction.__exit__.side_effect = RuntimeError("Synthetic commit failure")
            with self.assertRaises(RuntimeError):
                self.update()

        def test_response_excludes_credentials(self):
            result = self.update()
            response = UserProfileResponse(**vars(result))
            self.assertEqual(len(response.model_dump()), 9)
            for name in ("password_hash", "access_token", "refresh_token", "session_id"):
                self.assertNotIn(name, response.model_dump())


    print("=" * 65)
    print("DOCUFLOW AI - USER PROFILE SERVICE TESTS")
    print("=" * 65)

    unittest.main(verbosity=2)