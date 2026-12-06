# DOCUFLOW AI - PASSWORD RECOVERY REQUEST SERVICE

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.model_registry import User

from backend.app.db.repositories.otp_challenge_repository import (
    OTPChallengeRepository,
    OTPOwnerNotFoundError
)

from .database_connection import DatabaseConnection

from .email_service import (
    normalize_email,
    EmailValidationError
)

from .password_service import PasswordService

from .rate_limit_service import (
    RateLimitService,
    RateLimitRequest
)

from .otp_challenge_service import (
    OTPChallengeService,
    IssuedOTP,
    OTPEligibilityError,
    OTPResendCooldownError
)

from .email_delivery_service import (
    EmailDeliveryService,
    EmailDeliveryError,
    EmailDeliveryValidationError
)


# ==========================================
# 1. GENERIC RECOVERY RESPONSE
# ==========================================

RECOVERY_MESSAGE = (
    "If an eligible account exists, "
    "a password recovery code will be sent."
)


# ==========================================
# 2. CUSTOM EXCEPTIONS
# ==========================================

class PasswordRecoveryRequestError(RuntimeError):
    """Password recovery request failed."""


class PasswordRecoveryRateLimitError(
    PasswordRecoveryRequestError
):

    def __init__(self, retry_after_seconds: int):

        super().__init__(
            "Too many recovery requests."
        )

        self.retry_after_seconds = retry_after_seconds


# ==========================================
# 3. PASSWORD RECOVERY REQUEST SERVICE
# ==========================================

class PasswordRecoveryRequestService:

    def __init__(
        self,
        database: DatabaseConnection,
        challenge_service: OTPChallengeService,
        rate_limiter: RateLimitService,
        email_delivery: EmailDeliveryService
    ):

        self._database = database
        self._challenge_service = challenge_service
        self._rate_limiter = rate_limiter
        self._email_delivery = email_delivery

    # ======================================
    # 4. INDEPENDENT IP RATE LIMITING
    # ======================================

    def _reserve_ip(
        self,
        scope: str,
        client_ip: str
    ) -> None:

        decision = self._rate_limiter.reserve([
            RateLimitRequest(
                scope,
                client_ip
            )
        ])

        if not decision.allowed:

            raise PasswordRecoveryRateLimitError(
                decision.retry_after_seconds
            )

    # ======================================
    # 5. ACCOUNT ELIGIBILITY
    # ======================================

    @staticmethod
    def _is_eligible(user: User | None) -> bool:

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
    # 6. LOAD ACCOUNT BY EMAIL
    # ======================================

    @staticmethod
    def _load_user(
        session: Session,
        email: str,
        *,
        lock: bool = False
    ) -> User | None:

        statement = select(User).where(
            User.email == email
        )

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

    # ======================================
    # 7. INVALIDATE FAILED DELIVERY
    # ======================================

    def _invalidate_failed_delivery(
        self,
        user_id: UUID,
        issued: IssuedOTP
    ) -> None:

        with self._database.transaction() as session:

            repository = OTPChallengeRepository(
                session,
                user_id=user_id
            )

            try:

                repository.lock_owner()

            except OTPOwnerNotFoundError:

                return

            challenge = repository.get_challenge(
                issued.challenge_id,
                "email"
            )

            # Only invalidate the exact challenge
            # whose delivery failed.

            if (
                challenge is not None
                and challenge.consumed_at is None
                and challenge.invalidated_at is None
            ):

                challenge.invalidated_at = (
                    repository.database_time()
                )

                session.flush()

    # ======================================
    # 8. REQUEST PASSWORD RECOVERY
    # ======================================

    def request_recovery(
        self,
        *,
        email: str,
        client_ip: str
    ) -> str:

        # Reserve IP quotas independently.
        # Unknown accounts still consume IP quotas.

        self._reserve_ip(
            "password_reset_ip",
            client_ip
        )

        self._reserve_ip(
            "otp_send_ip",
            client_ip
        )

        # Invalid email addresses receive the
        # same generic recovery response.

        try:

            normalized_email = normalize_email(
                email
            )

        except EmailValidationError:

            return RECOVERY_MESSAGE

        # Apply destination quotas regardless of
        # whether the account actually exists.

        decision = self._rate_limiter.reserve([
            RateLimitRequest(
                "password_reset_email",
                normalized_email
            ),
            RateLimitRequest(
                "otp_send_destination",
                normalized_email
            )
        ])

        if not decision.allowed:

            return RECOVERY_MESSAGE

        # Find an eligible account without
        # disclosing whether it exists.

        with self._database.transaction() as session:

            user = self._load_user(
                session,
                normalized_email
            )

            if not self._is_eligible(user):

                return RECOVERY_MESSAGE

            user_id = user.id

        # Only eligible accounts reserve the
        # shared email delivery quota.

        global_decision = (
            self._rate_limiter.reserve([
                RateLimitRequest(
                    "otp_send_global",
                    "email"
                )
            ])
        )

        if not global_decision.allowed:

            return RECOVERY_MESSAGE

        # Revalidate the account under a row lock
        # before generating a recovery challenge.

        try:

            with self._database.transaction() as session:

                user = self._load_user(
                    session,
                    normalized_email,
                    lock=True
                )

                if (
                    not self._is_eligible(user)
                    or user.id != user_id
                ):

                    return RECOVERY_MESSAGE

                issued = self._challenge_service.issue(
                    session,
                    channel="email",
                    user_id=user_id
                )

        except (
            OTPEligibilityError,
            OTPResendCooldownError,
            OTPOwnerNotFoundError
        ):

            return RECOVERY_MESSAGE

        # The challenge has committed successfully.
        # Only now may its original code be delivered.

        try:

            self._email_delivery.send_otp(
                recipient=issued.destination,
                code=issued.code,
                purpose="password_reset"
            )

        except (
            EmailDeliveryError,
            EmailDeliveryValidationError
        ):

            self._invalidate_failed_delivery(
                user_id,
                issued
            )

        # Never expose the account ID, challenge ID,
        # destination, original OTP or protected digest.

        return RECOVERY_MESSAGE


# ==========================================
# 9. AUTOMATED SERVICE TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch
    from uuid import uuid4

    from .rate_limit_service import RateLimitDecision


    class PasswordRecoveryRequestTests(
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
            self.challenge_service = MagicMock()
            self.rate_limiter = MagicMock()
            self.email_delivery = MagicMock()

            self.service = PasswordRecoveryRequestService(
                database=self.database,
                challenge_service=self.challenge_service,
                rate_limiter=self.rate_limiter,
                email_delivery=self.email_delivery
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

            self.issued = IssuedOTP(
                challenge_id=uuid4(),
                channel="email",
                purpose="password_reset",
                expires_at=(
                    self.now + timedelta(minutes=5)
                ),
                destination=self.user.email,
                code="012345"
            )

            self.challenge_service.issue.return_value = (
                self.issued
            )

        def request(self, email="customer@example.com"):

            return self.service.request_recovery(
                email=email,
                client_ip="192.0.2.10"
            )

        # ==================================
        # SUCCESSFUL RECOVERY
        # ==================================

        def test_recovery_email_sent_after_commit(self):

            def check_delivery(**kwargs):

                self.assertEqual(
                    self.transaction.__exit__.call_count,
                    2
                )

                self.assertEqual(
                    self.transaction.__exit__.call_args.args,
                    (None, None, None)
                )

            self.email_delivery.send_otp.side_effect = (
                check_delivery
            )

            result = self.request()

            self.assertEqual(
                result,
                RECOVERY_MESSAGE
            )

            self.challenge_service.issue.assert_called_once_with(
                self.session,
                channel="email",
                user_id=self.user.id
            )

            self.email_delivery.send_otp.assert_called_once_with(
                recipient=self.user.email,
                code="012345",
                purpose="password_reset"
            )

        def test_email_normalization(self):

            result = self.request(
                "CUSTOMER@EXAMPLE.COM"
            )

            self.assertEqual(result, RECOVERY_MESSAGE)

            calls = (
                self.rate_limiter.reserve.call_args_list
            )

            self.assertEqual(
                calls[2].args[0],
                [
                    RateLimitRequest(
                        "password_reset_email",
                        "customer@example.com"
                    ),
                    RateLimitRequest(
                        "otp_send_destination",
                        "customer@example.com"
                    )
                ]
            )

        # ==================================
        # ACCOUNT ENUMERATION PROTECTION
        # ==================================

        def test_unknown_account_generic_response(self):

            self.session.execute.return_value.scalar_one_or_none.return_value = (
                None
            )

            self.assertEqual(
                self.request(),
                RECOVERY_MESSAGE
            )

            self.challenge_service.issue.assert_not_called()
            self.email_delivery.send_otp.assert_not_called()

            # Unknown accounts must not consume
            # the global email delivery quota.

            self.assertEqual(
                self.rate_limiter.reserve.call_count,
                3
            )

        def test_inactive_account_generic_response(self):

            self.user.is_active = False

            self.assertEqual(
                self.request(),
                RECOVERY_MESSAGE
            )

            self.challenge_service.issue.assert_not_called()

        def test_unverified_account_rejected(self):

            self.user.phone_verified_at = None

            self.assertEqual(
                self.request(),
                RECOVERY_MESSAGE
            )

            self.email_delivery.send_otp.assert_not_called()

        def test_invalid_email_generic_response(self):

            self.assertEqual(
                self.request("invalid-email"),
                RECOVERY_MESSAGE
            )

            self.assertEqual(
                self.rate_limiter.reserve.call_count,
                2
            )

            self.database.transaction.assert_not_called()

        # ==================================
        # RATE LIMITING
        # ==================================

        def test_ip_quota_blocks_recovery(self):

            self.rate_limiter.reserve.return_value = (
                RateLimitDecision(
                    allowed=False,
                    retry_after_seconds=60
                )
            )

            with self.assertRaises(
                PasswordRecoveryRateLimitError
            ) as captured:

                self.request()

            self.assertEqual(
                captured.exception.retry_after_seconds,
                60
            )

            self.database.transaction.assert_not_called()

        def test_destination_quota_generic_response(self):

            self.rate_limiter.reserve.side_effect = [
                RateLimitDecision(allowed=True),
                RateLimitDecision(allowed=True),
                RateLimitDecision(
                    allowed=False,
                    retry_after_seconds=60
                )
            ]

            self.assertEqual(
                self.request(),
                RECOVERY_MESSAGE
            )

            self.database.transaction.assert_not_called()

        def test_global_quota_generic_response(self):

            self.rate_limiter.reserve.side_effect = [
                RateLimitDecision(allowed=True),
                RateLimitDecision(allowed=True),
                RateLimitDecision(allowed=True),
                RateLimitDecision(
                    allowed=False,
                    retry_after_seconds=60
                )
            ]

            self.assertEqual(
                self.request(),
                RECOVERY_MESSAGE
            )

            self.challenge_service.issue.assert_not_called()

        # ==================================
        # OTP AND ACCOUNT STATE PROTECTION
        # ==================================

        def test_resend_cooldown_generic_response(self):

            self.challenge_service.issue.side_effect = (
                OTPResendCooldownError(45)
            )

            self.assertEqual(
                self.request(),
                RECOVERY_MESSAGE
            )

            self.email_delivery.send_otp.assert_not_called()

        def test_changed_account_rejected(self):

            changed_user = SimpleNamespace(
                **vars(self.user)
            )

            changed_user.id = uuid4()

            self.session.execute.return_value.scalar_one_or_none.side_effect = [
                self.user,
                changed_user
            ]

            self.assertEqual(
                self.request(),
                RECOVERY_MESSAGE
            )

            self.challenge_service.issue.assert_not_called()

        # ==================================
        # DELIVERY FAILURE PROTECTION
        # ==================================

        def test_failed_delivery_invalidates_challenge(self):

            self.email_delivery.send_otp.side_effect = (
                EmailDeliveryError(
                    "SYNTHETIC_PROVIDER_FAILURE"
                )
            )

            with patch.object(
                self.service,
                "_invalidate_failed_delivery"
            ) as invalidate:

                result = self.request()

                invalidate.assert_called_once_with(
                    self.user.id,
                    self.issued
                )

                self.assertEqual(
                    result,
                    RECOVERY_MESSAGE
                )

        def test_commit_failure_prevents_delivery(self):

            self.transaction.__exit__.side_effect = [
                False,
                RuntimeError(
                    "Synthetic database commit failure"
                )
            ]

            with self.assertRaises(RuntimeError):

                self.request()

            self.email_delivery.send_otp.assert_not_called()

        def test_response_excludes_sensitive_values(self):

            response = self.request()

            self.assertNotIn(
                self.issued.code,
                response
            )

            self.assertNotIn(
                str(self.issued.challenge_id),
                response
            )

            self.assertNotIn(
                self.user.email,
                response
            )

            self.assertNotIn(
                str(self.user.id),
                response
            )


    unittest.main(verbosity=2)