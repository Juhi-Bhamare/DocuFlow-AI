# DOCUFLOW AI - SECURE PASSWORD CHANGE SERVICE

from dataclasses import dataclass
from datetime import datetime
from threading import BoundedSemaphore
from uuid import UUID

from sqlalchemy import select, update, text, func

from backend.app.db.model_registry import (
    User,
    AuthSession,
    OTPChallenge,
    PasswordResetCredential
)

from .database_connection import DatabaseConnection
from .auth_config import AuthSettings

from .password_service import (
    PasswordService,
    PasswordValidationError,
    PasswordHashingError,
    validate_password
)

from .token_service import (
    TokenService,
    TokenPurpose
)

from .login_credential_service import (
    LoginCredentialService
)

from .access_token_service import (
    AccessTokenService,
    InvalidAccessToken
)


# ==========================================
# 1. CUSTOM EXCEPTIONS
# ==========================================

class PasswordChangeError(RuntimeError):
    """Password change operation failed."""


class PasswordChangeValidationError(PasswordChangeError):
    """Invalid new password."""


class PasswordChangeBusyError(PasswordChangeError):
    """Password hashing capacity is exhausted."""


# ==========================================
# 2. PASSWORD CHANGE RESULT
# ==========================================

@dataclass(frozen=True)
class PasswordChangeResult:

    user_id: UUID
    password_changed_at: datetime
    revoked_session_count: int


# ==========================================
# 3. PASSWORD CHANGE SERVICE
# ==========================================

class PasswordChangeService:

    def __init__(
        self,
        database: DatabaseConnection,
        settings: AuthSettings,
        credential_service: LoginCredentialService,
        hash_slots: BoundedSemaphore | None = None
    ):

        if not isinstance(settings, AuthSettings):

            raise PasswordChangeError(
                "Invalid authentication settings."
            )

        self._database = database
        self._credentials = credential_service
        self._access = AccessTokenService(database)
        self._tokens = TokenService()
        self._passwords = PasswordService()

        self._hash_slots = (
            hash_slots
            if hash_slots is not None
            else BoundedSemaphore(
                settings.password_hash_concurrency
            )
        )

    @staticmethod
    def _invalid_access():

        return InvalidAccessToken(
            "Invalid or expired access token."
        )

    # ======================================
    # 4. VALIDATE THE NEW PASSWORD
    # ======================================

    @staticmethod
    def _validate_new_password(
        current_password,
        new_password
    ):

        try:

            current = validate_password(
                current_password
            )

            new = validate_password(
                new_password
            )

        except PasswordValidationError:

            raise PasswordChangeValidationError(
                "Password does not meet security requirements."
            ) from None

        if current == new:

            raise PasswordChangeValidationError(
                "New password must differ from the current password."
            )

        return new

    # ======================================
    # 5. CONTROLLED PASSWORD HASHING
    # ======================================

    def _hash_password(self, password):

        if not self._hash_slots.acquire(
            blocking=False
        ):

            raise PasswordChangeBusyError(
                "Password change is temporarily busy."
            )

        try:

            return self._passwords.hash_password(
                password
            )

        except PasswordValidationError:

            raise PasswordChangeValidationError(
                "Password does not meet security requirements."
            ) from None

        except PasswordHashingError:

            raise PasswordChangeError(
                "Unable to protect new password."
            ) from None

        finally:

            self._hash_slots.release()

    # ======================================
    # 6. LOCK AND REVALIDATE CURRENT SESSION
    # ======================================

    def _lock_session(
        self,
        session,
        principal,
        token_hash
    ):

        statement = (
            select(AuthSession)
            .where(
                AuthSession.id == principal.session_id,
                AuthSession.user_id == principal.user_id
            )
            .with_for_update()
            .execution_options(
                populate_existing=True
            )
        )

        record = session.execute(
            statement
        ).scalar_one_or_none()

        if record is None:

            raise self._invalid_access()

        # Read database time after obtaining locks.

        now = session.execute(
            text("SELECT clock_timestamp()")
        ).scalar_one()

        if (
            record.access_token_hash != token_hash
            or record.revoked_at is not None
            or not (
                record.created_at
                <= now
                < record.access_expires_at
                <= record.expires_at
            )
        ):

            raise self._invalid_access()

        return record, now

    # ======================================
    # 7. INVALIDATE RECOVERY CREDENTIALS
    # ======================================

    @staticmethod
    def _invalidate_recovery(
        session,
        user_id,
        now
    ):

        session.execute(
            update(PasswordResetCredential)
            .where(
                PasswordResetCredential.user_id
                == user_id,
                PasswordResetCredential.consumed_at.is_(None),
                PasswordResetCredential.invalidated_at.is_(None)
            )
            .values(
                invalidated_at=func.greatest(
                    now,
                    PasswordResetCredential.created_at
                )
            )
            .execution_options(
                synchronize_session=False
            )
        )

        session.execute(
            update(OTPChallenge)
            .where(
                OTPChallenge.user_id == user_id,
                OTPChallenge.purpose.in_(("password_reset", "email_change", "phone_change")),
                OTPChallenge.consumed_at.is_(None),
                OTPChallenge.invalidated_at.is_(None)
            )
            .values(
                invalidated_at=func.greatest(
                    now,
                    OTPChallenge.created_at
                )
            )
            .execution_options(
                synchronize_session=False
            )
        )

    # ======================================
    # 8. REVOKE ALL EXISTING SESSIONS
    # ======================================

    @staticmethod
    def _revoke_sessions(
        session,
        user_id,
        now
    ):

        statement = (
            update(AuthSession)
            .where(
                AuthSession.user_id == user_id,
                AuthSession.revoked_at.is_(None)
            )
            .values(
                revoked_at=func.greatest(
                    now,
                    AuthSession.created_at
                )
            )
            .returning(AuthSession.id)
            .execution_options(
                synchronize_session=False
            )
        )

        return len(
            session.execute(
                statement
            ).scalars().all()
        )

    # ======================================
    # 9. ATOMIC PASSWORD CHANGE
    # ======================================

    def change_password(
        self,
        *,
        access_token: str,
        current_password: str,
        new_password: str,
        client_ip: str
    ) -> PasswordChangeResult:

        # Authenticate the current access token.

        principal = self._access.authenticate(
            access_token
        )

        token_hash = self._tokens.hash_token(
            access_token,
            TokenPurpose.ACCESS
        )

        # Resolve the email from the authenticated
        # identity, never from user-supplied input.

        with self._database.transaction() as session:

            email = session.execute(
                select(User.email).where(
                    User.id == principal.user_id
                )
            ).scalar_one_or_none()

            if email is None:

                raise self._invalid_access()

        # Verify the existing password using our
        # persistent login rate limiting service.

        proof = self._credentials.authenticate(
            email=email,
            password=current_password,
            client_ip=client_ip
        )

        if proof.user_id != principal.user_id:

            raise self._invalid_access()

        normalized_password = (
            self._validate_new_password(
                current_password,
                new_password
            )
        )

        # Argon2id hashing must occur outside
        # the database transaction.

        password_hash = self._hash_password(
            normalized_password
        )

        with self._database.transaction() as session:

            # Maintain our established lock order:
            # User -> AuthSession.
            #
            # Revalidate the password proof after
            # acquiring the user row lock.

            user = self._credentials.lock_verified_user(
                session,
                proof
            )

            if user.id != principal.user_id:

                raise self._invalid_access()

            _, now = self._lock_session(
                session,
                principal,
                token_hash
            )

            user_id = user.id

            # Replace the password securely.

            user.password_hash = password_hash
            user.updated_at = now

            session.flush()

            # Invalidate outstanding recovery
            # credentials and password recovery OTPs.

            self._invalidate_recovery(
                session,
                user_id,
                now
            )

            # Revoke all existing authentication
            # sessions, including the current one.

            revoked_count = self._revoke_sessions(
                session,
                user_id,
                now
            )

            session.flush()

        # Report success only after commit.

        return PasswordChangeResult(
            user_id=user_id,
            password_changed_at=now,
            revoked_session_count=revoked_count
        )


# ==========================================
# 10. AUTOMATED SERVICE TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from datetime import timedelta, timezone
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch
    from uuid import uuid4

    from pydantic import SecretStr
    from sqlalchemy.dialects import postgresql

    from .login_credential_service import (
        InvalidLoginCredentials
    )


    class PasswordChangeServiceTests(unittest.TestCase):

        @classmethod
        def setUpClass(cls):

            cls.current_password = (
                "Synthetic-Old-Password-2026!"
            )

            cls.new_password = (
                "Synthetic-New-Password-2026!"
            )

            cls.old_hash = PasswordService().hash_password(
                cls.current_password
            )

        def setUp(self):

            self.database = MagicMock()
            self.credentials = MagicMock()

            self.settings = AuthSettings(
                otp_secret_key=SecretStr("a" * 64)
            )

            self.service = PasswordChangeService(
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

            self.now = datetime.now(timezone.utc)

            self.access_token = (
                TokenService().generate_token()
            )

            self.user = SimpleNamespace(
                id=uuid4(),
                email="customer@example.com",
                password_hash=self.old_hash,
                updated_at=self.now,
                is_active=True
            )

            self.principal = SimpleNamespace(
                user_id=self.user.id,
                session_id=uuid4()
            )

            self.proof = SimpleNamespace(
                user_id=self.user.id,
                email=self.user.email,
                password_hash=self.old_hash
            )

            self.auth_session = SimpleNamespace(
                id=self.principal.session_id,
                user_id=self.user.id,
                access_token_hash=(
                    TokenService().hash_token(
                        self.access_token,
                        TokenPurpose.ACCESS
                    )
                ),
                created_at=(
                    self.now - timedelta(minutes=5)
                ),
                access_expires_at=(
                    self.now + timedelta(minutes=10)
                ),
                expires_at=(
                    self.now + timedelta(hours=23)
                ),
                revoked_at=None
            )

            access_patch = patch.object(
                self.service._access,
                "authenticate",
                return_value=self.principal
            )

            self.authenticate_access = (
                access_patch.start()
            )

            self.addCleanup(access_patch.stop)

            self.credentials.authenticate.return_value = (
                self.proof
            )

            self.credentials.lock_verified_user.return_value = (
                self.user
            )

            self.session.execute.return_value.scalar_one_or_none.side_effect = [
                self.user.email,
                self.auth_session
            ]

            self.session.execute.return_value.scalar_one.return_value = (
                self.now
            )

            self.session.execute.return_value.scalars.return_value.all.return_value = [
                self.auth_session.id,
                uuid4()
            ]

        def change(self, **overrides):

            arguments = {
                "access_token": self.access_token,
                "current_password": self.current_password,
                "new_password": self.new_password,
                "client_ip": "192.0.2.10"
            }

            arguments.update(overrides)

            return self.service.change_password(
                **arguments
            )

        # ==================================
        # SUCCESSFUL PASSWORD CHANGE
        # ==================================

        def test_successful_password_change(self):

            result = self.change()

            passwords = PasswordService()

            self.assertTrue(
                passwords.verify_password(
                    self.new_password,
                    self.user.password_hash
                )
            )

            self.assertFalse(
                passwords.verify_password(
                    self.current_password,
                    self.user.password_hash
                )
            )

            self.assertEqual(
                result.user_id,
                self.user.id
            )

            self.assertEqual(
                result.password_changed_at,
                self.now
            )

            self.assertEqual(
                result.revoked_session_count,
                2
            )

            self.assertTrue(self.user.is_active)

            self.credentials.authenticate.assert_called_once_with(
                email=self.user.email,
                password=self.current_password,
                client_ip="192.0.2.10"
            )

        # ==================================
        # AUTHENTICATION PROTECTION
        # ==================================

        def test_invalid_access_token_rejected(self):

            self.authenticate_access.side_effect = (
                InvalidAccessToken(
                    "Invalid or expired access token."
                )
            )

            with self.assertRaises(InvalidAccessToken):

                self.change()

            self.credentials.authenticate.assert_not_called()
            self.database.transaction.assert_not_called()

        def test_incorrect_current_password_rejected(self):

            self.credentials.authenticate.side_effect = (
                InvalidLoginCredentials(
                    "Invalid email or password."
                )
            )

            with self.assertRaises(
                InvalidLoginCredentials
            ):

                self.change()

            self.assertTrue(
                self.user.password_hash == self.old_hash
            )

            self.session.flush.assert_not_called()

        def test_cross_account_proof_rejected(self):

            self.proof.user_id = uuid4()

            with self.assertRaises(InvalidAccessToken):

                self.change()

            self.session.flush.assert_not_called()

        def test_stale_password_proof_rejected(self):

            self.credentials.lock_verified_user.side_effect = (
                InvalidLoginCredentials(
                    "Invalid email or password."
                )
            )

            with self.assertRaises(
                InvalidLoginCredentials
            ):

                self.change()

            self.assertTrue(
                self.user.password_hash == self.old_hash
            )

            self.session.flush.assert_not_called()

        # ==================================
        # PASSWORD VALIDATION
        # ==================================

        def test_same_password_rejected(self):

            with self.assertRaises(
                PasswordChangeValidationError
            ):

                self.change(
                    new_password=self.current_password
                )

            self.session.flush.assert_not_called()

        def test_invalid_new_password_rejected(self):

            with self.assertRaises(
                PasswordChangeValidationError
            ):

                self.change(
                    new_password="short"
                )

            self.assertTrue(
                self.user.password_hash == self.old_hash
            )

            self.session.flush.assert_not_called()

        # ==================================
        # SESSION REVALIDATION
        # ==================================

        def test_expired_session_rejected(self):

            self.auth_session.access_expires_at = (
                self.now
            )

            with self.assertRaises(InvalidAccessToken):

                self.change()

            self.session.flush.assert_not_called()

        def test_revoked_session_rejected(self):

            self.auth_session.revoked_at = self.now

            with self.assertRaises(InvalidAccessToken):

                self.change()

            self.session.flush.assert_not_called()

        def test_replaced_access_token_rejected(self):

            self.auth_session.access_token_hash = (
                TokenService().hash_token(
                    TokenService().generate_token(),
                    TokenPurpose.ACCESS
                )
            )

            with self.assertRaises(InvalidAccessToken):

                self.change()

            self.session.flush.assert_not_called()

        # ==================================
        # HASHING CAPACITY AND TRANSACTIONS
        # ==================================

        def test_hashing_capacity_limit(self):

            slots = self.settings.password_hash_concurrency

            for _ in range(slots):

                self.assertTrue(
                    self.service._hash_slots.acquire(
                        blocking=False
                    )
                )

            try:

                with self.assertRaises(
                    PasswordChangeBusyError
                ):

                    self.change()

            finally:

                for _ in range(slots):

                    self.service._hash_slots.release()

            self.session.flush.assert_not_called()

        def test_hashing_outside_transaction(self):

            original_hash = self.service._hash_password

            def check_hash(password):

                self.transaction.__exit__.assert_called_once_with(
                    None, None, None
                )

                return original_hash(password)

            with patch.object(
                self.service,
                "_hash_password",
                side_effect=check_hash
            ):

                self.change()

        def test_commit_failure_does_not_report_success(self):

            self.transaction.__exit__.side_effect = [
                False,
                RuntimeError(
                    "Synthetic commit failure"
                )
            ]

            with self.assertRaises(RuntimeError):

                self.change()

        # ==================================
        # OWNER-SCOPED INVALIDATION
        # ==================================

        def test_invalidation_queries_are_owner_scoped(self):

            self.change()

            statements = [
                call.args[0].compile(
                    dialect=postgresql.dialect()
                )
                for call in self.session.execute.call_args_list
                if getattr(
                    call.args[0],
                    "is_update",
                    False
                )
            ]

            self.assertEqual(len(statements), 3)

            tables = (
                "password_reset_credentials",
                "otp_challenges",
                "auth_sessions"
            )

            for compiled, table in zip(
                statements,
                tables
            ):

                sql = str(compiled)

                self.assertIn(
                    f"UPDATE docuflow.{table}",
                    sql
                )

                self.assertIn(
                    f"{table}.user_id =",
                    sql
                )

                self.assertIn(
                    self.user.id,
                    compiled.params.values()
                )

        def test_result_excludes_sensitive_values(self):

            result = self.change()

            for attribute in (
                "password",
                "password_hash",
                "current_password",
                "new_password",
                "access_token",
                "refresh_token"
            ):

                self.assertFalse(
                    hasattr(result, attribute)
                )

            self.assertNotIn(
                self.new_password,
                repr(result)
            )

            self.assertNotIn(
                self.access_token,
                repr(result)
            )


    unittest.main(verbosity=2)
