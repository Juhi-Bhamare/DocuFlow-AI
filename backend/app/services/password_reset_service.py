# DOCUFLOW AI - SECURE PASSWORD RESET SERVICE

from dataclasses import dataclass
from datetime import datetime
from threading import BoundedSemaphore
from uuid import UUID

from sqlalchemy import select, update, text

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
    PasswordHashingError
)

from .token_service import (
    TokenService,
    TokenPurpose,
    TokenValidationError
)

from .rate_limit_service import (
    RateLimitService,
    RateLimitRequest
)


# ==========================================
# 1. CUSTOM EXCEPTIONS
# ==========================================

class PasswordResetError(RuntimeError):
    """Password reset operation failed."""


class InvalidPasswordResetToken(PasswordResetError):
    """Invalid or unavailable reset credential."""


class PasswordResetValidationError(PasswordResetError):
    """New password does not meet requirements."""


class PasswordResetBusyError(PasswordResetError):
    """Password hashing capacity is exhausted."""


class PasswordResetRateLimitError(PasswordResetError):

    def __init__(self, retry_after_seconds: int):

        super().__init__(
            "Too many password recovery requests."
        )

        self.retry_after_seconds = retry_after_seconds


# ==========================================
# 2. PASSWORD RESET RESULT
# ==========================================

@dataclass(frozen=True)
class PasswordResetResult:

    user_id: UUID
    password_reset_at: datetime
    revoked_session_count: int


# ==========================================
# 3. PASSWORD RESET SERVICE
# ==========================================

class PasswordResetService:

    def __init__(
        self,
        database: DatabaseConnection,
        settings: AuthSettings,
        rate_limiter: RateLimitService,
        hash_slots: BoundedSemaphore | None = None
    ):

        if not isinstance(settings, AuthSettings):

            raise PasswordResetError(
                "Invalid authentication settings."
            )

        self._database = database
        self._settings = settings
        self._rate_limiter = rate_limiter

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
    def _invalid_token():

        return InvalidPasswordResetToken(
            "Invalid or expired password reset token."
        )

    # ======================================
    # 4. RATE LIMITING AND TOKEN PROTECTION
    # ======================================

    def _reserve_ip(self, client_ip: str):

        decision = self._rate_limiter.reserve([
            RateLimitRequest(
                "password_reset_ip",
                client_ip
            )
        ])

        if not decision.allowed:

            raise PasswordResetRateLimitError(
                decision.retry_after_seconds
            )

    def _hash_reset_token(self, reset_token: str):

        try:

            return self._tokens.hash_token(
                reset_token,
                TokenPurpose.PASSWORD_RESET
            )

        except TokenValidationError:

            raise self._invalid_token() from None

    # ======================================
    # 5. DATABASE CLOCK
    # ======================================

    @staticmethod
    def _database_time(session):

        return session.execute(
            text("SELECT clock_timestamp()")
        ).scalar_one()

    # ======================================
    # 6. LOAD RECOVERY CONTEXT
    # ======================================

    def _load_context(
        self,
        session,
        token_hash,
        *,
        lock=False
    ):

        lookup = session.execute(
            select(
                PasswordResetCredential.id,
                PasswordResetCredential.user_id,
                PasswordResetCredential.otp_challenge_id
            ).where(
                PasswordResetCredential.token_hash
                == token_hash
            )
        ).one_or_none()

        if lookup is None:

            raise self._invalid_token()

        # All cooperating recovery operations
        # must lock the user before other records.

        def get_record(statement):

            if lock:

                statement = (
                    statement.with_for_update()
                    .execution_options(
                        populate_existing=True
                    )
                )

            return session.execute(
                statement
            ).scalar_one_or_none()

        user = get_record(
            select(User).where(
                User.id == lookup.user_id
            )
        )

        if user is None:

            raise self._invalid_token()

        challenge = get_record(
            select(OTPChallenge).where(
                OTPChallenge.id
                == lookup.otp_challenge_id,
                OTPChallenge.user_id == user.id
            )
        )

        credential = get_record(
            select(PasswordResetCredential).where(
                PasswordResetCredential.id == lookup.id,
                PasswordResetCredential.user_id == user.id,
                PasswordResetCredential.token_hash
                == token_hash,
                PasswordResetCredential.otp_challenge_id
                == lookup.otp_challenge_id
            )
        )

        if challenge is None or credential is None:

            raise self._invalid_token()

        return user, challenge, credential

    # ======================================
    # 7. VALIDATE RECOVERY ELIGIBILITY
    # ======================================

    def _validate_context(
        self,
        user,
        challenge,
        credential,
        now
    ):

        if (
            user.is_active is not True
            or user.email_verified_at is None
            or user.phone_verified_at is None
            or not user.phone_number
            or not PasswordService.is_supported_hash(
                user.password_hash
            )
        ):

            raise self._invalid_token()

        if (
            credential.user_id != user.id
            or credential.otp_challenge_id != challenge.id
            or credential.consumed_at is not None
            or credential.invalidated_at is not None
            or not (
                credential.created_at
                <= now
                < credential.expires_at
            )
        ):

            raise self._invalid_token()

        # The reset credential must belong to
        # a successfully consumed recovery OTP.

        if (
            challenge.user_id != user.id
            or challenge.pending_registration_id is not None
            or challenge.channel != "email"
            or challenge.purpose != "password_reset"
            or challenge.destination != user.email
            or challenge.consumed_at is None
            or challenge.invalidated_at is not None
            or challenge.failed_attempts >= challenge.max_attempts
        ):

            raise self._invalid_token()

        if not (
            challenge.created_at
            <= challenge.consumed_at
            < challenge.expires_at
            and challenge.consumed_at
            == credential.created_at
        ):

            raise self._invalid_token()

    @staticmethod
    def _snapshot(user, challenge, credential):

        return (
            user.id,
            user.email,
            user.password_hash,
            user.phone_number,
            user.email_verified_at,
            user.phone_verified_at,
            challenge.id,
            credential.id,
            credential.created_at,
            credential.expires_at
        )

    # ======================================
    # 8. CONTROLLED PASSWORD HASHING
    # ======================================

    def _hash_password(self, new_password):

        if not self._hash_slots.acquire(
            blocking=False
        ):

            raise PasswordResetBusyError(
                "Password reset is temporarily busy."
            )

        try:

            return self._passwords.hash_password(
                new_password
            )

        except PasswordValidationError:

            raise PasswordResetValidationError(
                "Password does not meet security requirements."
            ) from None

        except PasswordHashingError:

            raise PasswordResetError(
                "Unable to protect new password."
            ) from None

        finally:

            self._hash_slots.release()

    # ======================================
    # 9. INVALIDATE OUTSTANDING RECOVERY
    # ======================================

    @staticmethod
    def _invalidate_recovery(
        session,
        user_id,
        credential_id,
        now
    ):

        session.execute(
            update(PasswordResetCredential)
            .where(
                PasswordResetCredential.user_id
                == user_id,
                PasswordResetCredential.id
                != credential_id,
                PasswordResetCredential.consumed_at.is_(None),
                PasswordResetCredential.invalidated_at.is_(None)
            )
            .values(invalidated_at=now)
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
            .values(invalidated_at=now)
            .execution_options(
                synchronize_session=False
            )
        )

    # ======================================
    # 10. REVOKE EXISTING SESSIONS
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
                AuthSession.revoked_at.is_(None),
                AuthSession.created_at <= now
            )
            .values(revoked_at=now)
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
    # 11. ATOMIC PASSWORD RESET
    # ======================================

    def reset_password(
        self,
        *,
        reset_token: str,
        new_password: str,
        client_ip: str
    ) -> PasswordResetResult:

        # Invalid tokens also consume IP quota.

        self._reserve_ip(client_ip)

        token_hash = self._hash_reset_token(
            reset_token
        )

        # Validate before expensive password hashing.

        with self._database.transaction() as session:

            user, challenge, credential = (
                self._load_context(
                    session,
                    token_hash
                )
            )

            now = self._database_time(session)

            self._validate_context(
                user,
                challenge,
                credential,
                now
            )

            snapshot = self._snapshot(
                user,
                challenge,
                credential
            )

        # Avoid holding database locks during Argon2id.

        password_hash = self._hash_password(
            new_password
        )

        with self._database.transaction() as session:

            # Revalidate the entire recovery context
            # after acquiring the necessary row locks.

            user, challenge, credential = (
                self._load_context(
                    session,
                    token_hash,
                    lock=True
                )
            )

            now = self._database_time(session)

            self._validate_context(
                user,
                challenge,
                credential,
                now
            )

            if self._snapshot(
                user,
                challenge,
                credential
            ) != snapshot:

                raise self._invalid_token()

            user_id = user.id

            # Replace the protected password.

            user.password_hash = password_hash
            user.updated_at = now

            # Permanently consume this reset token.

            credential.consumed_at = now

            session.flush()

            # Invalidate other recovery credentials
            # and outstanding password recovery OTPs.

            self._invalidate_recovery(
                session,
                user_id,
                credential.id,
                now
            )

            # Revoke existing authentication sessions.

            revoked_count = self._revoke_sessions(
                session,
                user_id,
                now
            )

            session.flush()

        # Return success only after database commit.

        return PasswordResetResult(
            user_id=user_id,
            password_reset_at=now,
            revoked_session_count=revoked_count
        )


# ==========================================
# 12. AUTOMATED SERVICE TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from datetime import timedelta, timezone
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch
    from uuid import uuid4

    from pydantic import SecretStr
    from sqlalchemy.dialects import postgresql

    from .rate_limit_service import RateLimitDecision


    class PasswordResetServiceTests(unittest.TestCase):

        @classmethod
        def setUpClass(cls):

            cls.old_password = (
                "Synthetic-Old-Password-2026!"
            )

            cls.old_hash = PasswordService().hash_password(
                cls.old_password
            )

        def setUp(self):

            self.database = MagicMock()
            self.rate_limiter = MagicMock()

            self.rate_limiter.reserve.return_value = (
                RateLimitDecision(allowed=True)
            )

            self.settings = AuthSettings(
                otp_secret_key=SecretStr("a" * 64)
            )

            self.service = PasswordResetService(
                self.database,
                self.settings,
                self.rate_limiter
            )

            self.transaction = (
                self.database.transaction.return_value
            )

            self.transaction.__exit__.return_value = False

            self.session = (
                self.transaction.__enter__.return_value
            )

            self.now = datetime.now(timezone.utc)

            self.session.execute.return_value.scalar_one.return_value = (
                self.now
            )

            self.session.execute.return_value.scalars.return_value.all.return_value = [
                uuid4(),
                uuid4()
            ]

            self.token = TokenService().generate_token()

            self.new_password = (
                "Synthetic-New-Password-2026!"
            )

            self.user = SimpleNamespace(
                id=uuid4(),
                email="customer@example.com",
                phone_number="+918123456789",
                password_hash=self.old_hash,
                is_active=True,
                email_verified_at=(
                    self.now - timedelta(days=1)
                ),
                phone_verified_at=(
                    self.now - timedelta(days=1)
                ),
                updated_at=self.now
            )

            self.challenge = SimpleNamespace(
                id=uuid4(),
                user_id=self.user.id,
                pending_registration_id=None,
                destination=self.user.email,
                purpose="password_reset",
                channel="email",
                failed_attempts=0,
                max_attempts=5,
                created_at=(
                    self.now - timedelta(minutes=2)
                ),
                expires_at=(
                    self.now + timedelta(minutes=3)
                ),
                consumed_at=(
                    self.now - timedelta(minutes=1)
                ),
                invalidated_at=None
            )

            self.credential = SimpleNamespace(
                id=uuid4(),
                user_id=self.user.id,
                otp_challenge_id=self.challenge.id,
                created_at=self.challenge.consumed_at,
                expires_at=(
                    self.challenge.consumed_at
                    + timedelta(minutes=10)
                ),
                consumed_at=None,
                invalidated_at=None
            )

            context_patch = patch.object(
                self.service,
                "_load_context",
                return_value=(
                    self.user,
                    self.challenge,
                    self.credential
                )
            )

            self.load_context = context_patch.start()

            self.addCleanup(context_patch.stop)

        def reset(self, **overrides):

            arguments = {
                "reset_token": self.token,
                "new_password": self.new_password,
                "client_ip": "192.0.2.10"
            }

            arguments.update(overrides)

            return self.service.reset_password(
                **arguments
            )

        # ==================================
        # SUCCESSFUL PASSWORD RESET
        # ==================================

        def test_successful_password_reset(self):

            result = self.reset()

            passwords = PasswordService()

            self.assertTrue(
                passwords.verify_password(
                    self.new_password,
                    self.user.password_hash
                )
            )

            self.assertFalse(
                passwords.verify_password(
                    self.old_password,
                    self.user.password_hash
                )
            )

            self.assertEqual(
                self.credential.consumed_at,
                self.now
            )

            self.assertEqual(
                result.password_reset_at,
                self.now
            )

            self.assertEqual(
                result.revoked_session_count,
                2
            )

            self.assertEqual(
                result.user_id,
                self.user.id
            )

            self.assertTrue(self.user.is_active)

        def test_consumed_token_cannot_be_reused(self):

            self.reset()

            with self.assertRaises(
                InvalidPasswordResetToken
            ):

                self.reset()

        # ==================================
        # TOKEN ELIGIBILITY
        # ==================================

        def test_expired_token_rejected(self):

            self.credential.expires_at = self.now

            with self.assertRaises(
                InvalidPasswordResetToken
            ):

                self.reset()

            self.assertIsNone(
                self.credential.consumed_at
            )

        def test_invalidated_token_rejected(self):

            self.credential.invalidated_at = self.now

            with self.assertRaises(
                InvalidPasswordResetToken
            ):

                self.reset()

        def test_inactive_account_rejected(self):

            self.user.is_active = False

            with self.assertRaises(
                InvalidPasswordResetToken
            ):

                self.reset()

        def test_unconsumed_recovery_otp_rejected(self):

            self.challenge.consumed_at = None

            with self.assertRaises(
                InvalidPasswordResetToken
            ):

                self.reset()

        def test_cross_account_credential_rejected(self):

            self.challenge.user_id = uuid4()

            with self.assertRaises(
                InvalidPasswordResetToken
            ):

                self.reset()

        def test_malformed_token_consumes_ip_quota(self):

            with self.assertRaises(
                InvalidPasswordResetToken
            ):

                self.reset(reset_token="invalid")

            self.rate_limiter.reserve.assert_called_once_with([
                RateLimitRequest(
                    "password_reset_ip",
                    "192.0.2.10"
                )
            ])

            self.database.transaction.assert_not_called()

        # ==================================
        # PASSWORD VALIDATION
        # ==================================

        def test_invalid_password_preserves_token(self):

            with self.assertRaises(
                PasswordResetValidationError
            ):

                self.reset(new_password="short")

            self.assertIsNone(
                self.credential.consumed_at
            )

            self.assertTrue(
                self.user.password_hash == self.old_hash
            )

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
                    PasswordResetBusyError
                ):

                    self.reset()

            finally:

                for _ in range(slots):

                    self.service._hash_slots.release()

        # ==================================
        # CONCURRENT STATE PROTECTION
        # ==================================

        def test_context_revalidated_under_lock(self):

            self.reset()

            self.assertEqual(
                self.load_context.call_count,
                2
            )

            self.assertTrue(
                self.load_context.call_args.kwargs["lock"]
            )

        def test_changed_password_rejects_stale_context(self):

            changed_user = SimpleNamespace(
                **vars(self.user)
            )

            changed_user.password_hash = (
                PasswordService().hash_password(
                    "Different-Synthetic-Password!"
                )
            )

            self.load_context.side_effect = [
                (
                    self.user,
                    self.challenge,
                    self.credential
                ),
                (
                    changed_user,
                    self.challenge,
                    self.credential
                )
            ]

            with self.assertRaises(
                InvalidPasswordResetToken
            ):

                self.reset()

            self.assertIsNone(
                self.credential.consumed_at
            )

        # ==================================
        # SESSION AND RECOVERY INVALIDATION
        # ==================================

        def test_invalidation_queries_are_owner_scoped(self):

            self.reset()

            statements = []

            for call in self.session.execute.call_args_list:

                statement = call.args[0]

                if getattr(statement, "is_update", False):

                    statements.append(
                        statement.compile(
                            dialect=postgresql.dialect()
                        )
                    )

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

                self.assertIn(
                    f"UPDATE docuflow.{table}",
                    str(compiled)
                )

                self.assertIn(
                    f"{table}.user_id =",
                    str(compiled)
                )

                self.assertIn(
                    self.user.id,
                    compiled.params.values()
                )

        # ==================================
        # RATE LIMITING AND TRANSACTION SAFETY
        # ==================================

        def test_ip_rate_limit_blocks_reset(self):

            self.rate_limiter.reserve.return_value = (
                RateLimitDecision(
                    allowed=False,
                    retry_after_seconds=60
                )
            )

            with self.assertRaises(
                PasswordResetRateLimitError
            ):

                self.reset()

            self.database.transaction.assert_not_called()

        def test_commit_failure_does_not_report_success(self):

            self.transaction.__exit__.side_effect = [
                False,
                RuntimeError(
                    "Synthetic commit failure"
                )
            ]

            with self.assertRaises(RuntimeError):

                self.reset()

        def test_result_excludes_sensitive_credentials(self):

            result = self.reset()

            self.assertFalse(
                hasattr(result, "password_hash")
            )

            self.assertFalse(
                hasattr(result, "reset_token")
            )

            self.assertNotIn(
                self.new_password,
                repr(result)
            )

            self.assertNotIn(
                self.token,
                repr(result)
            )


    unittest.main(verbosity=2)
