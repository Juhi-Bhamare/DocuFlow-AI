# DOCUFLOW AI - OTP LIFECYCLE POLICY

import math

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum


# ==========================================
# 1. CUSTOM EXCEPTION
# ==========================================

class OTPLifecycleError(ValueError):
    """Invalid OTP lifecycle state or configuration."""


# ==========================================
# 2. OTP CHALLENGE STATUS
# ==========================================

class OTPChallengeStatus(str, Enum):

    ACTIVE = "active"
    EXPIRED = "expired"
    EXHAUSTED = "exhausted"
    CONSUMED = "consumed"
    INVALIDATED = "invalidated"


class OTPVerificationStatus(str, Enum):

    VERIFIED = "verified"
    INCORRECT = "incorrect"
    EXPIRED = "expired"
    EXHAUSTED = "exhausted"
    CONSUMED = "consumed"
    INVALIDATED = "invalidated"


# ==========================================
# 3. IMMUTABLE OTP STATE
# ==========================================

@dataclass(frozen=True)
class OTPChallengeState:

    created_at: datetime

    expires_at: datetime

    failed_attempts: int = 0

    max_attempts: int = 5

    consumed_at: datetime | None = None

    invalidated_at: datetime | None = None


# ==========================================
# 4. VERIFICATION DECISION
# ==========================================

@dataclass(frozen=True)
class OTPVerificationDecision:

    status: OTPVerificationStatus

    failed_attempts: int

    remaining_attempts: int

    consumed_at: datetime | None = None

    @property
    def verified(self) -> bool:

        return (
            self.status
            == OTPVerificationStatus.VERIFIED
        )


# ==========================================
# 5. OTP LIFECYCLE POLICY
# ==========================================

class OTPLifecyclePolicy:

    @staticmethod
    def validate_timestamp(
        value: datetime
    ) -> None:

        if (
            not isinstance(value, datetime)
            or value.utcoffset() is None
        ):

            raise OTPLifecycleError(
                "Timezone-aware timestamp required."
            )

    @classmethod
    def validate_state(
        cls,
        state: OTPChallengeState
    ) -> None:

        if not isinstance(
            state,
            OTPChallengeState
        ):

            raise OTPLifecycleError(
                "Invalid OTP challenge state."
            )

        cls.validate_timestamp(state.created_at)
        cls.validate_timestamp(state.expires_at)

        lifetime = (
            state.expires_at - state.created_at
        ).total_seconds()

        if not 0 < lifetime <= 600:

            raise OTPLifecycleError(
                "Invalid OTP challenge lifetime."
            )

        if (
            type(state.max_attempts) is not int
            or not 1 <= state.max_attempts <= 5
        ):

            raise OTPLifecycleError(
                "Invalid maximum attempt count."
            )

        if (
            type(state.failed_attempts) is not int
            or not (
                0 <= state.failed_attempts
                <= state.max_attempts
            )
        ):

            raise OTPLifecycleError(
                "Invalid failed attempt count."
            )

        if (
            state.consumed_at is not None
            and state.invalidated_at is not None
        ):

            raise OTPLifecycleError(
                "OTP cannot be consumed and invalidated."
            )

        if state.consumed_at is not None:

            cls.validate_timestamp(
                state.consumed_at
            )

            if (
                not (
                    state.created_at
                    <= state.consumed_at
                    < state.expires_at
                )
                or state.failed_attempts
                >= state.max_attempts
            ):

                raise OTPLifecycleError(
                    "Invalid OTP consumption state."
                )

        if state.invalidated_at is not None:

            cls.validate_timestamp(
                state.invalidated_at
            )

            if (
                state.invalidated_at
                < state.created_at
            ):

                raise OTPLifecycleError(
                    "Invalid OTP invalidation state."
                )

    # ======================================
    # 6. DETERMINE CHALLENGE STATUS
    # ======================================

    @classmethod
    def get_status(
        cls,
        state: OTPChallengeState,
        now: datetime
    ) -> OTPChallengeStatus:

        cls.validate_state(state)

        cls.validate_timestamp(now)

        if now < state.created_at:

            raise OTPLifecycleError(
                "Invalid OTP verification timestamp."
            )

        if state.consumed_at is not None:

            if state.consumed_at > now:

                raise OTPLifecycleError(
                    "Invalid OTP consumption timestamp."
                )

            return OTPChallengeStatus.CONSUMED

        if state.invalidated_at is not None:

            if state.invalidated_at > now:

                raise OTPLifecycleError(
                    "Invalid OTP invalidation timestamp."
                )

            return OTPChallengeStatus.INVALIDATED

        if now >= state.expires_at:

            return OTPChallengeStatus.EXPIRED

        if (
            state.failed_attempts
            >= state.max_attempts
        ):

            return OTPChallengeStatus.EXHAUSTED

        return OTPChallengeStatus.ACTIVE

    # ======================================
    # 7. CALCULATE OTP EXPIRATION
    # ======================================

    @classmethod
    def calculate_expiration(
        cls,
        now: datetime,
        validity_seconds: int = 300,
        owner_expires_at: datetime | None = None
    ) -> datetime:

        cls.validate_timestamp(now)

        if (
            type(validity_seconds) is not int
            or not 60 <= validity_seconds <= 600
        ):

            raise OTPLifecycleError(
                "Invalid OTP validity period."
            )

        expires_at = now + timedelta(
            seconds=validity_seconds
        )

        # Registration OTPs cannot remain valid
        # beyond their pending registration.

        if owner_expires_at is not None:

            cls.validate_timestamp(
                owner_expires_at
            )

            if owner_expires_at <= now:

                raise OTPLifecycleError(
                    "OTP owner has expired."
                )

            expires_at = min(
                expires_at,
                owner_expires_at
            )

        return expires_at

    # ======================================
    # 8. CALCULATE RESEND COOLDOWN
    # ======================================

    @classmethod
    def resend_wait_seconds(
        cls,
        previous_created_at: datetime,
        now: datetime,
        cooldown_seconds: int = 60
    ) -> int:

        cls.validate_timestamp(
            previous_created_at
        )

        cls.validate_timestamp(now)

        if (
            type(cooldown_seconds) is not int
            or not 30 <= cooldown_seconds <= 300
        ):

            raise OTPLifecycleError(
                "Invalid OTP resend cooldown."
            )

        if now < previous_created_at:

            raise OTPLifecycleError(
                "Invalid OTP resend timestamp."
            )

        available_at = (
            previous_created_at
            + timedelta(seconds=cooldown_seconds)
        )

        remaining = (
            available_at - now
        ).total_seconds()

        return max(
            0,
            math.ceil(remaining)
        )

    # ======================================
    # 9. EVALUATE OTP VERIFICATION
    # ======================================

    @classmethod
    def evaluate_verification(
        cls,
        state: OTPChallengeState,
        now: datetime,
        code_matches: bool
    ) -> OTPVerificationDecision:

        if type(code_matches) is not bool:

            raise OTPLifecycleError(
                "Invalid OTP comparison result."
            )

        status = cls.get_status(
            state,
            now
        )

        # Reject terminal or expired challenges
        # even if the supplied OTP is correct.

        if status != OTPChallengeStatus.ACTIVE:

            return OTPVerificationDecision(
                status=OTPVerificationStatus(
                    status.value
                ),
                failed_attempts=state.failed_attempts,
                remaining_attempts=0
            )

        # A correct OTP must be consumed atomically
        # by the upcoming database workflow.

        if code_matches:

            return OTPVerificationDecision(
                status=OTPVerificationStatus.VERIFIED,
                failed_attempts=state.failed_attempts,
                remaining_attempts=0,
                consumed_at=now
            )

        # Count an incorrect verification attempt.

        failed_attempts = (
            state.failed_attempts + 1
        )

        remaining_attempts = (
            state.max_attempts - failed_attempts
        )

        if remaining_attempts == 0:

            result_status = (
                OTPVerificationStatus.EXHAUSTED
            )

        else:

            result_status = (
                OTPVerificationStatus.INCORRECT
            )

        return OTPVerificationDecision(
            status=result_status,
            failed_attempts=failed_attempts,
            remaining_attempts=remaining_attempts
        )


# ==========================================
# 10. AUTOMATED LIFECYCLE TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from dataclasses import replace


    class OTPLifecyclePolicyTests(unittest.TestCase):

        def setUp(self):

            self.policy = OTPLifecyclePolicy()

            self.now = datetime(
                2026, 12, 6,
                12, 0, 0,
                tzinfo=timezone.utc
            )

            self.state = OTPChallengeState(
                created_at=self.now,
                expires_at=(
                    self.now
                    + timedelta(minutes=5)
                )
            )

        def test_default_expiration(self):

            expires = (
                self.policy.calculate_expiration(
                    self.now
                )
            )

            self.assertEqual(
                expires - self.now,
                timedelta(minutes=5)
            )

        def test_expiration_capped_by_owner(self):

            owner_expiration = (
                self.now + timedelta(seconds=45)
            )

            result = (
                self.policy.calculate_expiration(
                    self.now,
                    owner_expires_at=owner_expiration
                )
            )

            self.assertEqual(
                result,
                owner_expiration
            )

        def test_expired_owner_rejected(self):

            with self.assertRaises(
                OTPLifecycleError
            ):

                self.policy.calculate_expiration(
                    self.now,
                    owner_expires_at=self.now
                )

        def test_active_challenge(self):

            status = self.policy.get_status(
                self.state,
                self.now
            )

            self.assertEqual(
                status,
                OTPChallengeStatus.ACTIVE
            )

        def test_expiration_boundary(self):

            status = self.policy.get_status(
                self.state,
                self.state.expires_at
            )

            self.assertEqual(
                status,
                OTPChallengeStatus.EXPIRED
            )

        def test_correct_otp_verification(self):

            result = (
                self.policy.evaluate_verification(
                    self.state,
                    self.now,
                    True
                )
            )

            self.assertTrue(result.verified)

            self.assertEqual(
                result.consumed_at,
                self.now
            )

            self.assertEqual(
                result.failed_attempts,
                0
            )

        def test_incorrect_otp_increments_attempts(self):

            result = (
                self.policy.evaluate_verification(
                    self.state,
                    self.now,
                    False
                )
            )

            self.assertFalse(result.verified)

            self.assertEqual(
                result.status,
                OTPVerificationStatus.INCORRECT
            )

            self.assertEqual(
                result.failed_attempts,
                1
            )

            self.assertEqual(
                result.remaining_attempts,
                4
            )

            self.assertIsNone(
                result.consumed_at
            )

        def test_fifth_failure_exhausts_challenge(self):

            state = replace(
                self.state,
                failed_attempts=4
            )

            result = (
                self.policy.evaluate_verification(
                    state,
                    self.now,
                    False
                )
            )

            self.assertEqual(
                result.status,
                OTPVerificationStatus.EXHAUSTED
            )

            self.assertEqual(
                result.failed_attempts,
                5
            )

            self.assertEqual(
                result.remaining_attempts,
                0
            )

        def test_exhausted_otp_rejects_correct_code(self):

            state = replace(
                self.state,
                failed_attempts=5
            )

            result = (
                self.policy.evaluate_verification(
                    state,
                    self.now,
                    True
                )
            )

            self.assertFalse(result.verified)

            self.assertEqual(
                result.status,
                OTPVerificationStatus.EXHAUSTED
            )

            self.assertEqual(
                result.failed_attempts,
                5
            )

        def test_expired_otp_rejects_correct_code(self):

            result = (
                self.policy.evaluate_verification(
                    self.state,
                    self.state.expires_at,
                    True
                )
            )

            self.assertFalse(result.verified)

            self.assertEqual(
                result.status,
                OTPVerificationStatus.EXPIRED
            )

        def test_consumed_otp_cannot_be_reused(self):

            state = replace(
                self.state,
                consumed_at=self.now
            )

            result = (
                self.policy.evaluate_verification(
                    state,
                    self.now,
                    True
                )
            )

            self.assertFalse(result.verified)

            self.assertEqual(
                result.status,
                OTPVerificationStatus.CONSUMED
            )

        def test_invalidated_otp_rejected(self):

            state = replace(
                self.state,
                invalidated_at=self.now
            )

            result = (
                self.policy.evaluate_verification(
                    state,
                    self.now,
                    True
                )
            )

            self.assertFalse(result.verified)

            self.assertEqual(
                result.status,
                OTPVerificationStatus.INVALIDATED
            )

        def test_resend_cooldown(self):

            remaining = (
                self.policy.resend_wait_seconds(
                    self.now,
                    self.now + timedelta(seconds=20)
                )
            )

            self.assertEqual(
                remaining,
                40
            )

        def test_resend_boundary(self):

            remaining = (
                self.policy.resend_wait_seconds(
                    self.now,
                    self.now + timedelta(seconds=60)
                )
            )

            self.assertEqual(
                remaining,
                0
            )

        def test_fractional_cooldown_rounding(self):

            remaining = (
                self.policy.resend_wait_seconds(
                    self.now,
                    self.now + timedelta(seconds=59.5)
                )
            )

            self.assertEqual(
                remaining,
                1
            )

        def test_invalid_attempt_counts(self):

            for count in (-1, 6, True):

                state = replace(
                    self.state,
                    failed_attempts=count
                )

                with self.assertRaises(
                    OTPLifecycleError
                ):

                    self.policy.validate_state(
                        state
                    )

        def test_conflicting_terminal_states(self):

            state = replace(
                self.state,
                consumed_at=self.now,
                invalidated_at=self.now
            )

            with self.assertRaises(
                OTPLifecycleError
            ):

                self.policy.validate_state(
                    state
                )

        def test_timezone_required(self):

            with self.assertRaises(
                OTPLifecycleError
            ):

                self.policy.calculate_expiration(
                    self.now.replace(tzinfo=None)
                )

        def test_invalid_verification_timestamp(self):

            with self.assertRaises(
                OTPLifecycleError
            ):

                self.policy.get_status(
                    self.state,
                    self.now - timedelta(seconds=1)
                )

        def test_invalid_configuration_rejected(self):

            for validity in (0, 59, 601, True):

                with self.assertRaises(
                    OTPLifecycleError
                ):

                    self.policy.calculate_expiration(
                        self.now,
                        validity_seconds=validity
                    )

            for cooldown in (0, 29, 301, True):

                with self.assertRaises(
                    OTPLifecycleError
                ):

                    self.policy.resend_wait_seconds(
                        self.now,
                        self.now,
                        cooldown_seconds=cooldown
                    )

        def test_invalid_comparison_result(self):

            with self.assertRaises(
                OTPLifecycleError
            ):

                self.policy.evaluate_verification(
                    self.state,
                    self.now,
                    "true"
                )

        def test_verification_preserves_original_state(self):

            result = (
                self.policy.evaluate_verification(
                    self.state,
                    self.now,
                    False
                )
            )

            self.assertEqual(
                self.state.failed_attempts,
                0
            )

            self.assertEqual(
                result.failed_attempts,
                1
            )


    unittest.main(verbosity=2)