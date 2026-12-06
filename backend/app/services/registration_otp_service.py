# DOCUFLOW AI - REGISTRATION OTP ORCHESTRATION

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.db.model_registry import PendingRegistration

from backend.app.db.repositories.otp_challenge_repository import (
    OTPChallengeRepository,
    OTPOwnerNotFoundError
)

from .database_connection import DatabaseConnection

from .token_service import (
    TokenService,
    TokenPurpose,
    TokenValidationError
)

from .rate_limit_service import (
    RateLimitService,
    RateLimitRequest
)

from .otp_challenge_service import (
    OTPChallengeService,
    IssuedOTP
)

from .otp_lifecycle_policy import OTPVerificationDecision

from .email_delivery_service import (
    EmailDeliveryService,
    EmailDeliveryError,
    EmailDeliveryValidationError
)

from .sms_delivery_service import (
    SMSDeliveryService,
    SMSDeliveryError,
    SMSDeliveryValidationError
)


# ==========================================
# 1. CUSTOM EXCEPTIONS
# ==========================================

class RegistrationOTPError(RuntimeError):
    """Invalid registration verification operation."""


class RegistrationOTPUnavailable(RegistrationOTPError):
    """Registration verification is unavailable."""


class RegistrationOTPRateLimitError(RegistrationOTPError):

    def __init__(self, retry_after_seconds: int):

        super().__init__(
            "Too many verification requests."
        )

        self.retry_after_seconds = retry_after_seconds


class RegistrationOTPDeliveryError(RegistrationOTPError):
    """OTP delivery could not be completed."""


# ==========================================
# 2. SAFE ISSUANCE RESPONSE
# ==========================================

@dataclass(frozen=True)
class RegistrationOTPIssuanceResult:

    challenge_id: UUID
    channel: str
    expires_at: datetime


# ==========================================
# 3. REGISTRATION OTP SERVICE
# ==========================================

class RegistrationOTPService:

    def __init__(
        self,
        database: DatabaseConnection,
        challenge_service: OTPChallengeService,
        rate_limiter: RateLimitService,
        email_delivery: EmailDeliveryService,
        sms_delivery: SMSDeliveryService
    ):

        self._database = database
        self._challenge_service = challenge_service
        self._rate_limiter = rate_limiter
        self._email_delivery = email_delivery
        self._sms_delivery = sms_delivery

        self._tokens = TokenService()

    # ======================================
    # 4. VALIDATE CHANNEL
    # ======================================

    @staticmethod
    def _validate_channel(channel: str):

        if channel not in ("email", "sms"):

            raise RegistrationOTPError(
                "Unsupported verification channel."
            )

    # ======================================
    # 5. PROTECT REGISTRATION TOKEN
    # ======================================

    def _hash_registration_token(
        self,
        registration_token: str
    ) -> str:

        try:

            return self._tokens.hash_token(
                registration_token,
                TokenPurpose.REGISTRATION
            )

        except TokenValidationError:

            raise RegistrationOTPUnavailable(
                "Registration verification is unavailable."
            ) from None

    # ======================================
    # 6. RESOLVE PENDING REGISTRATION
    # ======================================

    def _load_registration(
        self,
        session: Session,
        token_hash: str,
        *,
        lock: bool = False
    ) -> PendingRegistration:

        statement = select(
            PendingRegistration
        ).where(
            PendingRegistration.registration_token_hash
            == token_hash
        )

        if lock:

            statement = (
                statement.with_for_update()
                .execution_options(
                    populate_existing=True
                )
            )

        registration = session.execute(
            statement
        ).scalar_one_or_none()

        now = session.execute(
            text("SELECT clock_timestamp()")
        ).scalar_one()

        if (
            registration is None
            or registration.consumed_at is not None
            or now < registration.created_at
            or now >= registration.expires_at
        ):

            raise RegistrationOTPUnavailable(
                "Registration verification is unavailable."
            )

        return registration

    # ======================================
    # 7. RESOLVE VERIFICATION DESTINATION
    # ======================================

    @staticmethod
    def _destination(
        registration: PendingRegistration,
        channel: str
    ) -> str:

        if channel == "email":

            return registration.email

        return registration.phone_number

    def _get_context(
        self,
        token_hash: str,
        channel: str
    ) -> tuple[UUID, str]:

        with self._database.transaction() as session:

            registration = self._load_registration(
                session,
                token_hash
            )

            return (
                registration.id,
                self._destination(
                    registration,
                    channel
                )
            )

    # ======================================
    # 8. ENFORCE RATE LIMITS
    # ======================================

    def _reserve(
        self,
        requests: list[RateLimitRequest]
    ) -> None:

        decision = self._rate_limiter.reserve(
            requests
        )

        if not decision.allowed:

            raise RegistrationOTPRateLimitError(
                decision.retry_after_seconds
            )

    # ======================================
    # 9. CONFIRM AUTHORIZED REGISTRATION
    # ======================================

    def _confirm_context(
        self,
        session: Session,
        token_hash: str,
        registration_id: UUID,
        destination: str,
        channel: str
    ) -> PendingRegistration:

        registration = self._load_registration(
            session,
            token_hash,
            lock=True
        )

        # Confirm the destination did not change
        # after reserving its rate limit quota.

        if (
            registration.id != registration_id
            or self._destination(
                registration,
                channel
            ) != destination
        ):

            raise RegistrationOTPUnavailable(
                "Registration verification is unavailable."
            )

        return registration

    # ======================================
    # 10. INVALIDATE FAILED DELIVERY
    # ======================================

    def _invalidate_failed_delivery(
        self,
        registration_id: UUID,
        issued: IssuedOTP
    ) -> None:

        with self._database.transaction() as session:

            repository = OTPChallengeRepository(
                session,
                pending_registration_id=registration_id
            )

            try:

                repository.lock_owner()

            except OTPOwnerNotFoundError:

                return

            challenge = repository.get_challenge(
                issued.challenge_id,
                issued.channel
            )

            # Never invalidate a different challenge
            # or overwrite an existing terminal state.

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
    # 11. DELIVER COMMITTED OTP
    # ======================================

    def _deliver(
        self,
        registration_id: UUID,
        issued: IssuedOTP
    ) -> None:

        delivery_service = (
            self._email_delivery
            if issued.channel == "email"
            else self._sms_delivery
        )

        try:

            delivery_service.send_otp(
                recipient=issued.destination,
                code=issued.code,
                purpose="registration"
            )

        except (
            EmailDeliveryError,
            EmailDeliveryValidationError,
            SMSDeliveryError,
            SMSDeliveryValidationError
        ):

            # Delivery may have failed after submission.
            # Invalidate this specific OTP conservatively.

            try:

                self._invalidate_failed_delivery(
                    registration_id,
                    issued
                )

            except SQLAlchemyError:

                raise RegistrationOTPDeliveryError(
                    "Delivery failed; challenge invalidation "
                    "could not be confirmed."
                ) from None

            raise RegistrationOTPDeliveryError(
                "Unable to deliver verification code."
            ) from None

    # ======================================
    # 12. REQUEST REGISTRATION OTP
    # ======================================

    def request_otp(
        self,
        *,
        registration_token: str,
        channel: str,
        client_ip: str
    ) -> RegistrationOTPIssuanceResult:

        self._validate_channel(channel)

        # Reserve IP quota independently.
        # Invalid tokens still consume IP quota.

        self._reserve([
            RateLimitRequest(
                "otp_send_ip",
                client_ip
            )
        ])

        token_hash = self._hash_registration_token(
            registration_token
        )

        registration_id, destination = (
            self._get_context(
                token_hash,
                channel
            )
        )

        # Atomically reserve destination and global
        # delivery quotas outside the OTP transaction.

        self._reserve([
            RateLimitRequest(
                "otp_send_destination",
                destination
            ),
            RateLimitRequest(
                "otp_send_global",
                channel
            )
        ])

        with self._database.transaction() as session:

            self._confirm_context(
                session,
                token_hash,
                registration_id,
                destination,
                channel
            )

            issued = self._challenge_service.issue(
                session,
                channel=channel,
                pending_registration_id=registration_id
            )

        # The database transaction has committed.
        # Never deliver an uncommitted OTP.

        self._deliver(
            registration_id,
            issued
        )

        # Do not return the original OTP or its digest.

        return RegistrationOTPIssuanceResult(
            challenge_id=issued.challenge_id,
            channel=issued.channel,
            expires_at=issued.expires_at
        )

    # ======================================
    # 13. VERIFY REGISTRATION OTP
    # ======================================

    def verify_otp(
        self,
        *,
        registration_token: str,
        challenge_id: UUID,
        channel: str,
        code: str,
        client_ip: str
    ) -> OTPVerificationDecision:

        self._validate_channel(channel)

        # Count verification requests independently
        # of whether the registration token is valid.

        self._reserve([
            RateLimitRequest(
                "otp_verify_ip",
                client_ip
            )
        ])

        if not isinstance(challenge_id, UUID):

            raise RegistrationOTPUnavailable(
                "Registration verification is unavailable."
            )

        token_hash = self._hash_registration_token(
            registration_token
        )

        registration_id, destination = (
            self._get_context(
                token_hash,
                channel
            )
        )

        # This quota persists across OTP replacements.

        self._reserve([
            RateLimitRequest(
                "otp_verify_destination",
                destination
            )
        ])

        with self._database.transaction() as session:

            self._confirm_context(
                session,
                token_hash,
                registration_id,
                destination,
                channel
            )

            decision = self._challenge_service.verify(
                session,
                challenge_id=challenge_id,
                channel=channel,
                code=code,
                pending_registration_id=registration_id
            )

        # Failed attempts have now been committed.
        # Do not raise inside the transaction for
        # ordinary incorrect-code decisions.

        if decision is None:

            raise RegistrationOTPUnavailable(
                "Registration verification is unavailable."
            )

        return decision


# ==========================================
# 14. AUTOMATED ORCHESTRATION TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from datetime import timedelta, timezone
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch
    from uuid import uuid4

    from .rate_limit_service import RateLimitDecision

    from .otp_lifecycle_policy import OTPVerificationStatus


    class RegistrationOTPServiceTests(unittest.TestCase):

        def setUp(self):

            self.database = MagicMock()

            self.challenge_service = MagicMock()

            self.rate_limiter = MagicMock()

            self.email_delivery = MagicMock()

            self.sms_delivery = MagicMock()

            self.service = RegistrationOTPService(
                database=self.database,
                challenge_service=self.challenge_service,
                rate_limiter=self.rate_limiter,
                email_delivery=self.email_delivery,
                sms_delivery=self.sms_delivery
            )

            self.transaction = (
                self.database.transaction.return_value
            )

            self.transaction.__exit__.return_value = False

            self.session = (
                self.transaction.__enter__.return_value
            )

            self.token = "a" * 64

            self.registration = SimpleNamespace(
                id=uuid4(),
                email="customer@example.com",
                phone_number="+918123456789"
            )

            self.now = datetime(
                2026, 12, 6, 12, 0,
                tzinfo=timezone.utc
            )

            self.issued = IssuedOTP(
                challenge_id=uuid4(),
                channel="email",
                purpose="registration",
                expires_at=(
                    self.now + timedelta(minutes=5)
                ),
                destination=self.registration.email,
                code="012345"
            )

            self.challenge_service.issue.return_value = (
                self.issued
            )

            self.rate_limiter.reserve.return_value = (
                RateLimitDecision(allowed=True)
            )

            self.lookup_patch = patch.object(
                self.service,
                "_load_registration",
                return_value=self.registration
            )

            self.lookup = self.lookup_patch.start()

            self.addCleanup(self.lookup_patch.stop)

        def request(self, channel="email", token=None):

            return self.service.request_otp(
                registration_token=(
                    self.token if token is None else token
                ),
                channel=channel,
                client_ip="192.0.2.10"
            )

        def verify(self, code="012345"):

            return self.service.verify_otp(
                registration_token=self.token,
                challenge_id=self.issued.challenge_id,
                channel="email",
                code=code,
                client_ip="192.0.2.10"
            )

        def test_email_delivery_after_commit(self):

            def check_delivery(**kwargs):

                # Both the lookup and issuance
                # transactions must have exited.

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

            self.email_delivery.send_otp.assert_called_once_with(
                recipient=self.registration.email,
                code=self.issued.code,
                purpose="registration"
            )

            self.sms_delivery.send_otp.assert_not_called()

            self.assertEqual(
                result.challenge_id,
                self.issued.challenge_id
            )

            self.assertFalse(hasattr(result, "code"))
            self.assertFalse(hasattr(result, "otp_digest"))
            self.assertFalse(hasattr(result, "destination"))

        def test_sms_delivery_channel(self):

            self.challenge_service.issue.return_value = (
                IssuedOTP(
                    challenge_id=uuid4(),
                    channel="sms",
                    purpose="registration",
                    expires_at=self.issued.expires_at,
                    destination=self.registration.phone_number,
                    code="012345"
                )
            )

            result = self.request(channel="sms")

            self.assertEqual(result.channel, "sms")

            self.sms_delivery.send_otp.assert_called_once_with(
                recipient=self.registration.phone_number,
                code="012345",
                purpose="registration"
            )

            self.email_delivery.send_otp.assert_not_called()

        def test_ip_rate_limit_precedes_token_lookup(self):

            self.rate_limiter.reserve.return_value = (
                RateLimitDecision(
                    allowed=False,
                    retry_after_seconds=30
                )
            )

            with self.assertRaises(
                RegistrationOTPRateLimitError
            ) as captured:

                self.request()

            self.assertEqual(
                captured.exception.retry_after_seconds,
                30
            )

            self.lookup.assert_not_called()

            self.challenge_service.issue.assert_not_called()

        def test_invalid_token_still_consumes_ip_quota(self):

            with self.assertRaises(
                RegistrationOTPUnavailable
            ):

                self.request(token="invalid")

            self.rate_limiter.reserve.assert_called_once_with([
                RateLimitRequest(
                    "otp_send_ip",
                    "192.0.2.10"
                )
            ])

            self.lookup.assert_not_called()

        def test_delivery_quota_failure_blocks_issuance(self):

            self.rate_limiter.reserve.side_effect = [
                RateLimitDecision(allowed=True),
                RateLimitDecision(
                    allowed=False,
                    retry_after_seconds=60
                )
            ]

            with self.assertRaises(
                RegistrationOTPRateLimitError
            ):

                self.request()

            self.challenge_service.issue.assert_not_called()

            self.email_delivery.send_otp.assert_not_called()

        def test_changed_destination_rejected(self):

            changed_registration = SimpleNamespace(
                id=self.registration.id,
                email="changed@example.com",
                phone_number=self.registration.phone_number
            )

            self.lookup.side_effect = [
                self.registration,
                changed_registration
            ]

            with self.assertRaises(
                RegistrationOTPUnavailable
            ):

                self.request()

            self.challenge_service.issue.assert_not_called()

            self.email_delivery.send_otp.assert_not_called()

        def test_delivery_failure_invalidates_challenge(self):

            self.email_delivery.send_otp.side_effect = (
                EmailDeliveryError(
                    "SYNTHETIC_PROVIDER_ERROR"
                )
            )

            with patch.object(
                self.service,
                "_invalidate_failed_delivery"
            ) as invalidate:

                with self.assertRaises(
                    RegistrationOTPDeliveryError
                ) as captured:

                    self.request()

                invalidate.assert_called_once_with(
                    self.registration.id,
                    self.issued
                )

                self.assertNotIn(
                    "SYNTHETIC_PROVIDER_ERROR",
                    str(captured.exception)
                )

                self.assertNotIn(
                    self.issued.code,
                    str(captured.exception)
                )

        def test_incorrect_code_commits_failed_attempt(self):

            self.challenge_service.verify.return_value = (
                OTPVerificationDecision(
                    status=OTPVerificationStatus.INCORRECT,
                    failed_attempts=1,
                    remaining_attempts=4
                )
            )

            result = self.verify(code="999999")

            self.assertFalse(result.verified)

            self.assertEqual(
                result.failed_attempts,
                1
            )

            self.assertEqual(
                self.transaction.__exit__.call_args.args,
                (None, None, None)
            )

            calls = (
                self.rate_limiter.reserve.call_args_list
            )

            self.assertEqual(
                calls[0].args[0],
                [
                    RateLimitRequest(
                        "otp_verify_ip",
                        "192.0.2.10"
                    )
                ]
            )

            self.assertEqual(
                calls[1].args[0],
                [
                    RateLimitRequest(
                        "otp_verify_destination",
                        self.registration.email
                    )
                ]
            )

        def test_successful_verification(self):

            self.challenge_service.verify.return_value = (
                OTPVerificationDecision(
                    status=OTPVerificationStatus.VERIFIED,
                    failed_attempts=0,
                    remaining_attempts=0,
                    consumed_at=self.now
                )
            )

            result = self.verify()

            self.assertTrue(result.verified)

            self.challenge_service.verify.assert_called_once_with(
                self.session,
                challenge_id=self.issued.challenge_id,
                channel="email",
                code="012345",
                pending_registration_id=self.registration.id
            )

        def test_missing_challenge_rejected(self):

            self.challenge_service.verify.return_value = None

            with self.assertRaises(
                RegistrationOTPUnavailable
            ):

                self.verify()

            self.assertEqual(
                self.transaction.__exit__.call_args.args,
                (None, None, None)
            )


    unittest.main(verbosity=2)