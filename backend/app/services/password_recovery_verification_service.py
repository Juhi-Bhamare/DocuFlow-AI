# DOCUFLOW AI - PASSWORD RECOVERY OTP VERIFICATION

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import select, update

from backend.app.db.model_registry import (
    User,
    PasswordResetCredential
)

from backend.app.db.repositories.otp_challenge_repository import (
    OTPChallengeRepository
)

from .database_connection import DatabaseConnection
from .auth_config import AuthSettings
from .password_service import PasswordService

from .email_service import (
    normalize_email,
    EmailValidationError
)

from .token_service import (
    TokenService,
    TokenPurpose
)

from .rate_limit_service import (
    RateLimitService,
    RateLimitRequest
)

from .otp_challenge_service import (
    OTPChallengeService
)


# ==========================================
# 1. CUSTOM EXCEPTIONS
# ==========================================

class RecoveryVerificationError(RuntimeError):
    """Password recovery verification failed."""


class InvalidRecoveryCode(RecoveryVerificationError):
    """Invalid or unavailable recovery code."""


class RecoveryVerificationRateLimitError(
    RecoveryVerificationError
):

    def __init__(self, retry_after_seconds: int):

        super().__init__(
            "Too many verification requests."
        )

        self.retry_after_seconds = retry_after_seconds


# ==========================================
# 2. PASSWORD RESET CREDENTIAL RESULT
# ==========================================

@dataclass(frozen=True)
class PasswordResetCredentialResult:

    expires_at: datetime

    reset_token: str = field(repr=False)


# ==========================================
# 3. RECOVERY VERIFICATION SERVICE
# ==========================================

class PasswordRecoveryVerificationService:

    def __init__(
        self,
        database: DatabaseConnection,
        settings: AuthSettings,
        challenge_service: OTPChallengeService,
        rate_limiter: RateLimitService
    ):

        if not isinstance(settings, AuthSettings):

            raise RecoveryVerificationError(
                "Invalid authentication settings."
            )

        self._database = database
        self._settings = settings
        self._challenges = challenge_service
        self._rate_limiter = rate_limiter
        self._tokens = TokenService()

    # ======================================
    # 4. GENERIC VERIFICATION ERROR
    # ======================================

    @staticmethod
    def _invalid_code():

        return InvalidRecoveryCode(
            "Invalid or expired recovery code."
        )

    # ======================================
    # 5. RATE LIMITING
    # ======================================

    def _reserve(self, scope, subject):

        decision = self._rate_limiter.reserve([
            RateLimitRequest(
                scope,
                subject
            )
        ])

        if not decision.allowed:

            raise RecoveryVerificationRateLimitError(
                decision.retry_after_seconds
            )

    # ======================================
    # 6. ACCOUNT ELIGIBILITY
    # ======================================

    @staticmethod
    def _is_eligible(user):

        return (
            user is not None
            and user.is_active is True
            and user.email_verified_at is not None
            and user.phone_verified_at is not None
            and bool(user.phone_number)
            and PasswordService.is_supported_hash(
                user.password_hash
            )
        )

    # ======================================
    # 7. INVALIDATE PREVIOUS RESET TOKENS
    # ======================================

    @staticmethod
    def _invalidate_previous_credentials(
        session,
        user_id,
        now
    ):

        # Include expired credentials that have
        # not yet been consumed or invalidated.

        statement = (
            update(PasswordResetCredential)
            .where(
                PasswordResetCredential.user_id
                == user_id,
                PasswordResetCredential.consumed_at.is_(None),
                PasswordResetCredential.invalidated_at.is_(None)
            )
            .values(
                invalidated_at=now
            )
            .execution_options(
                synchronize_session=False
            )
        )

        session.execute(statement)

        session.flush()

    # ======================================
    # 8. VERIFY RECOVERY OTP
    # ======================================

    def verify_recovery(
        self,
        *,
        email: str,
        code: str,
        client_ip: str
    ) -> PasswordResetCredentialResult:

        # Reserve IP quota independently.
        # Invalid emails still consume this quota.

        self._reserve(
            "otp_verify_ip",
            client_ip
        )

        try:

            normalized_email = normalize_email(
                email
            )

        except EmailValidationError:

            raise self._invalid_code() from None

        # This quota applies across all replacement
        # OTPs and independent client IP addresses.

        self._reserve(
            "otp_verify_destination",
            normalized_email
        )

        result = None

        with self._database.transaction() as session:

            # Lock the user first, following our
            # established authentication lock order.

            statement = (
                select(User)
                .where(
                    User.email == normalized_email
                )
                .with_for_update()
                .execution_options(
                    populate_existing=True
                )
            )

            user = session.execute(
                statement
            ).scalar_one_or_none()

            if not self._is_eligible(user):

                raise self._invalid_code()

            repository = OTPChallengeRepository(
                session,
                user_id=user.id
            )

            repository.lock_owner()

            # Recovery requests deliberately do not
            # reveal challenge IDs to the client.

            challenge = repository.get_latest(
                "email"
            )

            if challenge is None:

                raise self._invalid_code()

            decision = self._challenges.verify(
                session,
                challenge_id=challenge.id,
                channel="email",
                code=code,
                user_id=user.id
            )

            # Ordinary failed verification must
            # commit its failed-attempt counter.
            #
            # Do not raise an exception here when
            # the code is incorrect.

            if decision is not None and decision.verified:

                now = decision.consumed_at

                if now is None:

                    raise RecoveryVerificationError(
                        "Invalid verification result."
                    )

                # Successful new verification
                # invalidates previous reset tokens.

                self._invalidate_previous_credentials(
                    session,
                    user.id,
                    now
                )

                reset_token = (
                    self._tokens.generate_token()
                )

                token_hash = self._tokens.hash_token(
                    reset_token,
                    TokenPurpose.PASSWORD_RESET
                )

                expires_at = now + timedelta(
                    seconds=(
                        self._settings
                        .password_reset_lifetime_seconds
                    )
                )

                credential = PasswordResetCredential(
                    id=uuid4(),
                    user_id=user.id,
                    otp_challenge_id=challenge.id,
                    token_hash=token_hash,
                    created_at=now,
                    expires_at=expires_at,
                    consumed_at=None,
                    invalidated_at=None
                )

                session.add(credential)

                session.flush()

                result = PasswordResetCredentialResult(
                    reset_token=reset_token,
                    expires_at=expires_at
                )

        # OTP consumption and credential creation
        # have now committed together.
        #
        # Failed OTP attempts have also committed.

        if result is None:

            raise self._invalid_code()

        return result


# ==========================================
# 9. AUTOMATED SERVICE TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from datetime import timezone
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch

    from pydantic import SecretStr
    from sqlalchemy.dialects import postgresql

    from .rate_limit_service import RateLimitDecision

    from .otp_lifecycle_policy import (
        OTPVerificationDecision,
        OTPVerificationStatus
    )


    class RecoveryVerificationTests(unittest.TestCase):

        @classmethod
        def setUpClass(cls):

            cls.password_hash = (
                PasswordService().hash_password(
                    "Synthetic-Secure-Password-2026!"
                )
            )

        def setUp(self):

            self.database = MagicMock()
            self.challenges = MagicMock()
            self.rate_limiter = MagicMock()

            self.settings = AuthSettings(
                otp_secret_key=SecretStr("a" * 64)
            )

            self.service = PasswordRecoveryVerificationService(
                database=self.database,
                settings=self.settings,
                challenge_service=self.challenges,
                rate_limiter=self.rate_limiter
            )

            self.rate_limiter.reserve.return_value = (
                RateLimitDecision(allowed=True)
            )

            self.transaction = (
                self.database.transaction.return_value
            )

            self.transaction.__exit__.return_value = False

            self.session = (
                self.transaction.__enter__.return_value
            )

            self.now = datetime.now(timezone.utc)

            self.user = SimpleNamespace(
                id=uuid4(),
                email="customer@example.com",
                phone_number="+918123456789",
                password_hash=self.password_hash,
                email_verified_at=self.now,
                phone_verified_at=self.now,
                is_active=True
            )

            self.session.execute.return_value.scalar_one_or_none.return_value = (
                self.user
            )

            self.challenge = SimpleNamespace(
                id=uuid4()
            )

            self.repository = MagicMock()

            self.repository.lock_owner.return_value = (
                self.user
            )

            self.repository.get_latest.return_value = (
                self.challenge
            )

            repository_patch = patch(
                f"{__name__}.OTPChallengeRepository",
                return_value=self.repository
            )

            repository_patch.start()

            self.addCleanup(repository_patch.stop)

            self.challenges.verify.return_value = (
                OTPVerificationDecision(
                    status=OTPVerificationStatus.VERIFIED,
                    failed_attempts=0,
                    remaining_attempts=0,
                    consumed_at=self.now
                )
            )

        def verify(self, **overrides):

            arguments = {
                "email": "customer@example.com",
                "code": "012345",
                "client_ip": "192.0.2.10"
            }

            arguments.update(overrides)

            return self.service.verify_recovery(
                **arguments
            )

        # ==================================
        # SUCCESSFUL VERIFICATION
        # ==================================

        def test_successful_reset_credential_issuance(self):

            result = self.verify()

            credential = (
                self.session.add.call_args.args[0]
            )

            self.assertIsInstance(
                credential,
                PasswordResetCredential
            )

            self.assertEqual(
                credential.user_id,
                self.user.id
            )

            self.assertEqual(
                credential.otp_challenge_id,
                self.challenge.id
            )

            self.assertIsNone(credential.consumed_at)
            self.assertIsNone(credential.invalidated_at)

            self.assertEqual(
                result.expires_at,
                self.now + timedelta(minutes=10)
            )

            self.assertEqual(
                credential.expires_at,
                result.expires_at
            )

            self.challenges.verify.assert_called_once_with(
                self.session,
                challenge_id=self.challenge.id,
                channel="email",
                code="012345",
                user_id=self.user.id
            )

            self.transaction.__exit__.assert_called_once_with(
                None, None, None
            )

        # ==================================
        # TOKEN PROTECTION
        # ==================================

        def test_reset_token_hash_storage(self):

            result = self.verify()

            credential = (
                self.session.add.call_args.args[0]
            )

            tokens = TokenService()

            self.assertTrue(
                tokens.is_valid_token(
                    result.reset_token
                )
            )

            self.assertNotEqual(
                result.reset_token,
                credential.token_hash
            )

            self.assertTrue(
                tokens.verify_token(
                    result.reset_token,
                    credential.token_hash,
                    TokenPurpose.PASSWORD_RESET
                )
            )

            self.assertFalse(
                tokens.verify_token(
                    result.reset_token,
                    credential.token_hash,
                    TokenPurpose.ACCESS
                )
            )

            self.assertNotIn(
                result.reset_token,
                repr(result)
            )

        # ==================================
        # PREVIOUS CREDENTIAL INVALIDATION
        # ==================================

        def test_previous_credentials_invalidated(self):

            def check_insert(credential):

                self.session.flush.assert_called_once()

                self.challenges.verify.assert_called_once()

            self.session.add.side_effect = check_insert

            self.verify()

            statement = (
                self.session.execute.call_args.args[0]
            )

            compiled = statement.compile(
                dialect=postgresql.dialect()
            )

            sql = str(compiled)

            self.assertIn(
                "UPDATE docuflow.password_reset_credentials",
                sql
            )

            self.assertIn(
                "consumed_at IS NULL",
                sql
            )

            self.assertIn(
                "invalidated_at IS NULL",
                sql
            )

            self.assertIn(
                self.user.id,
                compiled.params.values()
            )

        # ==================================
        # FAILED VERIFICATION
        # ==================================

        def test_incorrect_otp_commits_failed_attempt(self):

            self.challenges.verify.return_value = (
                OTPVerificationDecision(
                    status=OTPVerificationStatus.INCORRECT,
                    failed_attempts=1,
                    remaining_attempts=4
                )
            )

            with self.assertRaises(InvalidRecoveryCode):

                self.verify(code="999999")

            self.session.add.assert_not_called()

            # Verification failure is reported
            # after the transaction commits.

            self.transaction.__exit__.assert_called_once_with(
                None, None, None
            )

        def test_terminal_challenges_rejected(self):

            statuses = (
                OTPVerificationStatus.EXPIRED,
                OTPVerificationStatus.EXHAUSTED,
                OTPVerificationStatus.CONSUMED,
                OTPVerificationStatus.INVALIDATED
            )

            for status in statuses:

                with self.subTest(status=status):

                    self.challenges.verify.return_value = (
                        OTPVerificationDecision(
                            status=status,
                            failed_attempts=5,
                            remaining_attempts=0
                        )
                    )

                    with self.assertRaises(
                        InvalidRecoveryCode
                    ):

                        self.verify()

            self.session.add.assert_not_called()

        def test_missing_challenge_rejected(self):

            self.repository.get_latest.return_value = None

            with self.assertRaises(InvalidRecoveryCode):

                self.verify()

            self.challenges.verify.assert_not_called()

            self.session.add.assert_not_called()

        def test_unknown_account_generic_response(self):

            self.session.execute.return_value.scalar_one_or_none.return_value = (
                None
            )

            with self.assertRaises(
                InvalidRecoveryCode
            ) as captured:

                self.verify()

            self.assertEqual(
                str(captured.exception),
                "Invalid or expired recovery code."
            )

            self.challenges.verify.assert_not_called()

        def test_inactive_account_rejected(self):

            self.user.is_active = False

            with self.assertRaises(InvalidRecoveryCode):

                self.verify()

            self.session.add.assert_not_called()

        # ==================================
        # RATE LIMITING
        # ==================================

        def test_invalid_email_consumes_ip_quota(self):

            with self.assertRaises(InvalidRecoveryCode):

                self.verify(email="invalid-email")

            self.rate_limiter.reserve.assert_called_once_with([
                RateLimitRequest(
                    "otp_verify_ip",
                    "192.0.2.10"
                )
            ])

            self.database.transaction.assert_not_called()

        def test_ip_rate_limit_blocks_verification(self):

            self.rate_limiter.reserve.return_value = (
                RateLimitDecision(
                    allowed=False,
                    retry_after_seconds=30
                )
            )

            with self.assertRaises(
                RecoveryVerificationRateLimitError
            ) as captured:

                self.verify()

            self.assertEqual(
                captured.exception.retry_after_seconds,
                30
            )

            self.database.transaction.assert_not_called()

        def test_destination_rate_limit_blocks_verification(self):

            self.rate_limiter.reserve.side_effect = [
                RateLimitDecision(allowed=True),
                RateLimitDecision(
                    allowed=False,
                    retry_after_seconds=60
                )
            ]

            with self.assertRaises(
                RecoveryVerificationRateLimitError
            ):

                self.verify()

            self.database.transaction.assert_not_called()

        def test_email_normalization(self):

            self.verify(
                email="CUSTOMER@EXAMPLE.COM"
            )

            calls = (
                self.rate_limiter.reserve.call_args_list
            )

            self.assertEqual(
                calls[1].args[0],
                [
                    RateLimitRequest(
                        "otp_verify_destination",
                        "customer@example.com"
                    )
                ]
            )

        # ==================================
        # TRANSACTION SAFETY
        # ==================================

        def test_credential_insert_failure_propagates(self):

            self.session.flush.side_effect = [
                None,
                RuntimeError(
                    "Synthetic credential insert failure"
                )
            ]

            with self.assertRaises(RuntimeError):

                self.verify()

            self.assertIs(
                self.transaction.__exit__.call_args.args[0],
                RuntimeError
            )

        def test_commit_failure_does_not_return_token(self):

            self.transaction.__exit__.side_effect = (
                RuntimeError(
                    "Synthetic commit failure"
                )
            )

            with self.assertRaises(RuntimeError):

                self.verify()


    unittest.main(verbosity=2)