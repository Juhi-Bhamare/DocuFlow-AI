# DOCUFLOW AI - TRANSACTIONAL OTP CHALLENGE SERVICE

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from backend.app.db.repositories.otp_challenge_repository import (
    OTPChallengeRepository
)

from .auth_config import AuthSettings

from .otp_lifecycle_policy import (
    OTPChallengeState,
    OTPVerificationDecision,
    OTPLifecyclePolicy
)


# ==========================================
# 1. CUSTOM EXCEPTIONS
# ==========================================

class OTPChallengeServiceError(RuntimeError):
    """Invalid OTP challenge operation."""


class OTPEligibilityError(OTPChallengeServiceError):
    """The requested verification is unavailable."""


class OTPResendCooldownError(OTPChallengeServiceError):

    def __init__(self, retry_after_seconds: int):

        super().__init__(
            "OTP resend cooldown is active."
        )

        self.retry_after_seconds = retry_after_seconds


# ==========================================
# 2. INTERNAL OTP ISSUANCE RESULT
# ==========================================

@dataclass(frozen=True)
class IssuedOTP:

    challenge_id: UUID
    channel: str
    purpose: str
    expires_at: datetime

    destination: str = field(repr=False)
    code: str = field(repr=False)


# ==========================================
# 3. TRANSACTIONAL OTP SERVICE
# ==========================================

class OTPChallengeService:

    def __init__(self, settings: AuthSettings):

        if not isinstance(settings, AuthSettings):

            raise OTPChallengeServiceError(
                "Invalid authentication settings."
            )

        self._settings = settings

        self._otp = settings.build_otp_service()

        self._policy = OTPLifecyclePolicy()

    # ======================================
    # 4. VERIFY OWNER ELIGIBILITY
    # ======================================

    @staticmethod
    def _validate_eligibility(
        owner,
        purpose: str,
        channel: str,
        now: datetime
    ) -> None:

        if purpose == "registration":

            if (
                owner.consumed_at is not None
                or now < owner.created_at
                or now >= owner.expires_at
            ):

                raise OTPEligibilityError(
                    "Pending registration is unavailable."
                )

            if channel == "email":

                if owner.email_verified_at is not None:

                    raise OTPEligibilityError(
                        "Email verification is already complete."
                    )

            elif channel == "sms":

                if owner.email_verified_at is None:

                    raise OTPEligibilityError(
                        "Email verification is required first."
                    )

                if owner.phone_verified_at is not None:

                    raise OTPEligibilityError(
                        "Mobile verification is already complete."
                    )

            else:

                raise OTPEligibilityError(
                    "Unsupported verification channel."
                )

        elif purpose in ("password_reset", "email_change", "phone_change"):

            if (
                channel != ("sms" if purpose == "phone_change" else "email")
                or owner.is_active is not True
                or owner.email_verified_at is None
                or owner.phone_verified_at is None
                or not owner.password_hash
            ):

                raise OTPEligibilityError(
                    "Password recovery is unavailable."
                    if purpose == "password_reset"
                    else "Contact verification is unavailable."
                )

        else:

            raise OTPEligibilityError(
                "Unsupported verification purpose."
            )

    # ======================================
    # 5. ISSUE A NEW OTP CHALLENGE
    # ======================================

    # Contact-change callers must authenticate and revalidate the session
    # and password under the owner lock; this service only manages OTPs.
    def issue(
        self,
        session: Session,
        *,
        channel: str,
        pending_registration_id: UUID | None = None,
        user_id: UUID | None = None,
        purpose: str | None = None,
        replacement_destination: str | None = None
    ) -> IssuedOTP:

        repository = OTPChallengeRepository(
            session,
            pending_registration_id=pending_registration_id,
            user_id=user_id,
            purpose=purpose,
            replacement_destination=replacement_destination
        )

        # All cooperating OTP operations lock
        # the owner before touching challenges.

        owner = repository.lock_owner()

        destination = repository.get_destination(
            channel
        )

        previous = repository.get_latest(
            channel
        )

        # Read the database clock after obtaining locks.

        now = repository.database_time()

        self._validate_eligibility(
            owner,
            repository.purpose,
            channel,
            now
        )

        # Apply resend cooldown even to expired
        # or exhausted previous challenges.

        if previous is not None:

            wait_seconds = (
                self._policy.resend_wait_seconds(
                    previous_created_at=previous.created_at,
                    now=now,
                    cooldown_seconds=(
                        self._settings.otp_resend_cooldown_seconds
                    )
                )
            )

            if wait_seconds > 0:

                raise OTPResendCooldownError(
                    wait_seconds
                )

        owner_expires_at = (
            owner.expires_at
            if repository.purpose == "registration"
            else None
        )

        expires_at = self._policy.calculate_expiration(
            now=now,
            validity_seconds=(
                self._settings.otp_validity_seconds
            ),
            owner_expires_at=owner_expires_at
        )

        challenge_id = uuid4()

        code = self._otp.generate_code()

        digest = self._otp.hash_code(
            code,
            challenge_id,
            destination,
            repository.purpose,
            channel
        )

        # Invalidate all unresolved challenges
        # before inserting their replacement.

        repository.invalidate_open(
            channel,
            now
        )

        repository.create_challenge(
            challenge_id=challenge_id,
            channel=channel,
            otp_digest=digest,
            created_at=now,
            expires_at=expires_at,
            max_attempts=self._settings.otp_max_attempts
        )

        # The raw code is returned only to the internal
        # delivery workflow, never to a public API.

        return IssuedOTP(
            challenge_id=challenge_id,
            channel=channel,
            purpose=repository.purpose,
            expires_at=expires_at,
            destination=destination,
            code=code
        )

    # ======================================
    # 6. VERIFY AN EXISTING OTP CHALLENGE
    # ======================================

    def verify(
        self,
        session: Session,
        *,
        challenge_id: UUID,
        channel: str,
        code: str,
        pending_registration_id: UUID | None = None,
        user_id: UUID | None = None,
        purpose: str | None = None,
        replacement_destination: str | None = None
    ) -> OTPVerificationDecision | None:

        repository = OTPChallengeRepository(
            session,
            pending_registration_id=pending_registration_id,
            user_id=user_id,
            purpose=purpose,
            replacement_destination=replacement_destination
        )

        owner = repository.lock_owner()

        destination = repository.get_destination(
            channel
        )

        challenge = repository.get_challenge(
            challenge_id,
            channel
        )

        now = repository.database_time()

        self._validate_eligibility(
            owner,
            repository.purpose,
            channel,
            now
        )

        # Do not verify challenges belonging to
        # another owner or a changed destination.

        if (
            challenge is None
            or challenge.destination != destination
        ):

            return None

        state = OTPChallengeState(
            created_at=challenge.created_at,
            expires_at=challenge.expires_at,
            failed_attempts=challenge.failed_attempts,
            max_attempts=challenge.max_attempts,
            consumed_at=challenge.consumed_at,
            invalidated_at=challenge.invalidated_at
        )

        # The comparison is bound to the challenge,
        # destination, purpose and delivery channel.

        code_matches = self._otp.verify_code(
            code,
            challenge.otp_digest,
            challenge.id,
            destination,
            repository.purpose,
            channel
        )

        decision = self._policy.evaluate_verification(
            state=state,
            now=now,
            code_matches=code_matches
        )

        # Persist failed attempts without raising
        # an exception that would roll them back.

        challenge.failed_attempts = (
            decision.failed_attempts
        )

        if decision.verified:

            challenge.consumed_at = (
                decision.consumed_at
            )

            if repository.purpose == "registration":

                if channel == "email":

                    owner.email_verified_at = now

                else:

                    owner.phone_verified_at = now

        # PostgreSQL validates the changes here.
        # The calling workflow owns the transaction.

        session.flush()

        return decision


# ==========================================
# 7. AUTOMATED SERVICE TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from datetime import timedelta, timezone
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch

    from pydantic import SecretStr

    from .otp_lifecycle_policy import (
        OTPVerificationStatus
    )


    class OTPChallengeServiceTests(unittest.TestCase):

        def setUp(self):

            self.settings = AuthSettings(
                otp_secret_key=SecretStr("a" * 64)
            )

            self.service = OTPChallengeService(
                self.settings
            )

            self.session = MagicMock(spec=Session)

            self.registration_id = uuid4()

            self.now = datetime(
                2026, 12, 6, 12, 0,
                tzinfo=timezone.utc
            )

            self.owner = SimpleNamespace(
                created_at=(
                    self.now - timedelta(minutes=1)
                ),
                expires_at=(
                    self.now + timedelta(minutes=29)
                ),
                consumed_at=None,
                email_verified_at=None,
                phone_verified_at=None,
                email="customer@example.com",
                phone_number="+918123456789"
            )

            self.repository = MagicMock()

            self.repository.purpose = "registration"

            self.repository.lock_owner.return_value = (
                self.owner
            )

            self.repository.get_destination.return_value = (
                self.owner.email
            )

            self.repository.database_time.return_value = (
                self.now
            )

            self.repository.get_latest.return_value = None

            repository_patch = patch(
                f"{__name__}.OTPChallengeRepository",
                return_value=self.repository
            )

            self.repository_factory = (
                repository_patch.start()
            )

            self.addCleanup(repository_patch.stop)

        def issue(self, channel="email"):

            return self.service.issue(
                self.session,
                channel=channel,
                pending_registration_id=self.registration_id
            )

        def make_challenge(
            self,
            code="012345",
            channel="email"
        ):

            challenge_id = uuid4()

            destination = (
                self.repository.get_destination.return_value
            )

            challenge = SimpleNamespace(
                id=challenge_id,
                destination=destination,
                otp_digest=self.service._otp.hash_code(
                    code,
                    challenge_id,
                    destination,
                    self.repository.purpose,
                    channel
                ),
                created_at=(
                    self.now - timedelta(seconds=10)
                ),
                expires_at=(
                    self.now + timedelta(minutes=4)
                ),
                failed_attempts=0,
                max_attempts=5,
                consumed_at=None,
                invalidated_at=None
            )

            self.repository.get_challenge.return_value = (
                challenge
            )

            return challenge

        def verify(self, challenge, code, channel="email"):

            return self.service.verify(
                self.session,
                challenge_id=challenge.id,
                channel=channel,
                code=code,
                pending_registration_id=self.registration_id
            )

        def configure_recovery_owner(self, active=True):

            self.repository.purpose = "password_reset"

            self.owner.is_active = active

            self.owner.email_verified_at = (
                self.now - timedelta(days=1)
            )

            self.owner.phone_verified_at = (
                self.now - timedelta(days=1)
            )

            self.owner.password_hash = "synthetic-password-hash"

        def test_issue_registration_otp(self):

            issued = self.issue()

            self.assertEqual(len(issued.code), 6)

            self.assertEqual(
                issued.expires_at,
                self.now + timedelta(minutes=5)
            )

            self.assertEqual(
                issued.destination,
                self.owner.email
            )

            arguments = (
                self.repository.create_challenge.call_args.kwargs
            )

            self.assertNotIn("code", arguments)

            self.assertTrue(
                self.service._otp.verify_code(
                    issued.code,
                    arguments["otp_digest"],
                    issued.challenge_id,
                    issued.destination,
                    issued.purpose,
                    issued.channel
                )
            )

            self.repository.invalidate_open.assert_called_once_with(
                "email", self.now
            )

            self.assertNotIn(
                issued.code,
                repr(issued)
            )

            self.assertNotIn(
                issued.destination,
                repr(issued)
            )

        def test_resend_cooldown(self):

            self.repository.get_latest.return_value = (
                SimpleNamespace(
                    created_at=(
                        self.now - timedelta(seconds=20)
                    )
                )
            )

            with self.assertRaises(
                OTPResendCooldownError
            ) as captured:

                self.issue()

            self.assertEqual(
                captured.exception.retry_after_seconds,
                40
            )

            self.repository.invalidate_open.assert_not_called()

            self.repository.create_challenge.assert_not_called()

        def test_resend_after_cooldown(self):

            self.repository.get_latest.return_value = (
                SimpleNamespace(
                    created_at=(
                        self.now - timedelta(seconds=60)
                    )
                )
            )

            self.issue()

            self.repository.invalidate_open.assert_called_once()

            self.repository.create_challenge.assert_called_once()

        def test_expiration_capped_by_registration(self):

            self.owner.expires_at = (
                self.now + timedelta(seconds=45)
            )

            issued = self.issue()

            self.assertEqual(
                issued.expires_at,
                self.owner.expires_at
            )

        def test_expired_registration_rejected(self):

            self.owner.expires_at = self.now

            with self.assertRaises(OTPEligibilityError):

                self.issue()

            self.repository.create_challenge.assert_not_called()

        def test_sms_requires_email_verification(self):

            self.repository.get_destination.return_value = (
                self.owner.phone_number
            )

            with self.assertRaises(OTPEligibilityError):

                self.issue(channel="sms")

        def test_verified_email_cannot_request_another_otp(self):

            self.owner.email_verified_at = self.now

            with self.assertRaises(OTPEligibilityError):

                self.issue()

        def test_correct_email_otp_consumes_challenge(self):

            challenge = self.make_challenge()

            decision = self.verify(
                challenge,
                "012345"
            )

            self.assertTrue(decision.verified)

            self.assertEqual(
                challenge.consumed_at,
                self.now
            )

            self.assertEqual(
                self.owner.email_verified_at,
                self.now
            )

            self.session.flush.assert_called_once()

            with self.assertRaises(OTPEligibilityError):

                self.verify(challenge, "012345")

        def test_correct_sms_otp_verifies_phone(self):

            self.owner.email_verified_at = (
                self.now - timedelta(seconds=30)
            )

            self.repository.get_destination.return_value = (
                self.owner.phone_number
            )

            challenge = self.make_challenge(
                channel="sms"
            )

            decision = self.verify(
                challenge,
                "012345",
                channel="sms"
            )

            self.assertTrue(decision.verified)

            self.assertEqual(
                self.owner.phone_verified_at,
                self.now
            )

            self.assertEqual(
                challenge.consumed_at,
                self.now
            )

        def test_incorrect_otp_persists_failed_attempt(self):

            challenge = self.make_challenge()

            decision = self.verify(
                challenge,
                "999999"
            )

            self.assertFalse(decision.verified)

            self.assertEqual(
                decision.status,
                OTPVerificationStatus.INCORRECT
            )

            self.assertEqual(
                challenge.failed_attempts,
                1
            )

            self.assertIsNone(challenge.consumed_at)

            self.assertIsNone(
                self.owner.email_verified_at
            )

            self.session.flush.assert_called_once()

        def test_exhausted_challenge_rejects_correct_otp(self):

            challenge = self.make_challenge()

            challenge.failed_attempts = 4

            result = self.verify(
                challenge,
                "999999"
            )

            self.assertEqual(
                result.status,
                OTPVerificationStatus.EXHAUSTED
            )

            self.assertEqual(
                challenge.failed_attempts,
                5
            )

            result = self.verify(
                challenge,
                "012345"
            )

            self.assertFalse(result.verified)

            self.assertIsNone(challenge.consumed_at)

        def test_expired_challenge_rejected(self):

            challenge = self.make_challenge()

            challenge.expires_at = self.now

            decision = self.verify(
                challenge,
                "012345"
            )

            self.assertEqual(
                decision.status,
                OTPVerificationStatus.EXPIRED
            )

            self.assertIsNone(challenge.consumed_at)

        def test_missing_or_changed_challenge_rejected(self):

            challenge = self.make_challenge()

            challenge.destination = "different@example.com"

            self.assertIsNone(
                self.verify(challenge, "012345")
            )

            self.repository.get_challenge.return_value = None

            self.assertIsNone(
                self.verify(challenge, "012345")
            )

            self.session.flush.assert_not_called()

        def test_inactive_account_cannot_request_recovery(self):

            self.configure_recovery_owner(
                active=False
            )

            with self.assertRaises(OTPEligibilityError):

                self.service.issue(
                    self.session,
                    channel="email",
                    user_id=uuid4()
                )

            self.repository.create_challenge.assert_not_called()

        def test_password_recovery_consumption(self):

            self.configure_recovery_owner()

            user_id = uuid4()

            challenge = self.make_challenge()

            original_verification = (
                self.owner.email_verified_at
            )

            decision = self.service.verify(
                self.session,
                challenge_id=challenge.id,
                channel="email",
                code="012345",
                user_id=user_id
            )

            self.assertTrue(decision.verified)

            self.assertEqual(
                challenge.consumed_at,
                self.now
            )

            self.assertEqual(
                self.owner.email_verified_at,
                original_verification
            )

            replay = self.service.verify(
                self.session,
                challenge_id=challenge.id,
                channel="email",
                code="012345",
                user_id=user_id
            )

            self.assertEqual(
                replay.status,
                OTPVerificationStatus.CONSUMED
            )

            self.assertFalse(replay.verified)

        def test_service_does_not_commit_transaction(self):

            self.issue()

            challenge = self.make_challenge()

            self.verify(challenge, "012345")

            self.session.commit.assert_not_called()

            self.session.rollback.assert_not_called()


        def configure_contact_change(self, purpose):
            self.configure_recovery_owner()
            self.repository.purpose = purpose
            self.contact_user_id = uuid4()
            self.contact_channel = "email" if purpose == "email_change" else "sms"
            self.replacement = (
                "replacement@example.com" if purpose == "email_change"
                else "+918765432109"
            )
            self.repository.get_destination.return_value = self.replacement

        def issue_contact(self):
            return self.service.issue(
                self.session, channel=self.contact_channel,
                user_id=self.contact_user_id, purpose=self.repository.purpose,
                replacement_destination=self.replacement
            )

        def verify_contact(self, challenge, code):
            return self.service.verify(
                self.session, challenge_id=challenge.id,
                channel=self.contact_channel, code=code,
                user_id=self.contact_user_id, purpose=self.repository.purpose,
                replacement_destination=self.replacement
            )

        def test_contact_email_issue(self):
            self.configure_contact_change("email_change")
            issued = self.issue_contact()
            self.assertEqual(issued.destination, self.replacement)
            self.assertEqual(issued.purpose, "email_change")
            self.repository_factory.assert_called_once_with(
                self.session, pending_registration_id=None,
                user_id=self.contact_user_id, purpose="email_change",
                replacement_destination=self.replacement
            )
            self.assertEqual(self.owner.email, "customer@example.com")
            self.assertTrue(self.service._otp.verify_code(
                issued.code,
                self.repository.create_challenge.call_args.kwargs["otp_digest"],
                issued.challenge_id, self.replacement, "email_change", "email"
            ))

        def test_contact_phone_issue(self):
            self.configure_contact_change("phone_change")
            issued = self.issue_contact()
            self.assertEqual(issued.channel, "sms")
            self.assertEqual(issued.destination, self.replacement)
            self.assertEqual(self.owner.phone_number, "+918123456789")

        def test_contact_verification_consumes_without_mutating_owner(self):
            for purpose in ("email_change", "phone_change"):
                with self.subTest(purpose=purpose):
                    self.configure_contact_change(purpose)
                    before = vars(self.owner).copy()
                    challenge = self.make_challenge(channel=self.contact_channel)
                    decision = self.verify_contact(challenge, "012345")
                    self.assertTrue(decision.verified)
                    self.assertEqual(challenge.consumed_at, self.now)
                    self.assertEqual(vars(self.owner), before)
                    self.assertFalse(self.verify_contact(challenge, "012345").verified)

        def test_contact_wrong_code_increments_attempts(self):
            self.configure_contact_change("email_change")
            challenge = self.make_challenge()
            decision = self.verify_contact(challenge, "999999")
            self.assertFalse(decision.verified)
            self.assertEqual(challenge.failed_attempts, 1)
            self.assertIsNone(challenge.consumed_at)
            self.session.flush.assert_called_once()

        def test_contact_wrong_destination_rejected(self):
            self.configure_contact_change("email_change")
            challenge = self.make_challenge()
            challenge.destination = "different@example.com"
            self.assertIsNone(self.verify_contact(challenge, "012345"))
            self.session.flush.assert_not_called()

        def test_contact_inactive_account_rejected(self):
            self.configure_contact_change("email_change")
            self.owner.is_active = False
            with self.assertRaises(OTPEligibilityError):
                self.issue_contact()
            self.repository.create_challenge.assert_not_called()

        def test_contact_unverified_account_rejected(self):
            self.configure_contact_change("phone_change")
            self.owner.email_verified_at = None
            with self.assertRaises(OTPEligibilityError):
                self.issue_contact()
            self.repository.create_challenge.assert_not_called()

        def test_contact_channel_restrictions(self):
            self.configure_contact_change("email_change")
            for purpose, channel in (("email_change", "sms"), ("phone_change", "email")):
                with self.subTest(purpose=purpose):
                    with self.assertRaises(OTPEligibilityError):
                        self.service._validate_eligibility(self.owner, purpose, channel, self.now)

        def test_contact_resend_cooldown(self):
            self.configure_contact_change("phone_change")
            self.repository.get_latest.return_value = SimpleNamespace(
                created_at=self.now - timedelta(seconds=20)
            )
            with self.assertRaises(OTPResendCooldownError):
                self.issue_contact()
            self.repository.invalidate_open.assert_not_called()

        def test_contact_expiration(self):
            self.configure_contact_change("email_change")
            challenge = self.make_challenge()
            challenge.expires_at = self.now
            self.assertFalse(self.verify_contact(challenge, "012345").verified)
            self.assertIsNone(challenge.consumed_at)

    unittest.main(verbosity=2)