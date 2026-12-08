# DOCUFLOW AI - OTP CHALLENGE REPOSITORY

from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update, text
from sqlalchemy.orm import Session

from backend.app.db.model_registry import (
    User,
    PendingRegistration,
    OTPChallenge
)

from backend.app.services.otp_service import OTPService, OTPValidationError

from backend.app.services.otp_lifecycle_policy import (
    OTPChallengeState,
    OTPLifecyclePolicy
)


# ==========================================
# 1. CUSTOM EXCEPTIONS
# ==========================================

class OTPRepositoryError(RuntimeError):
    """Invalid OTP repository operation."""


class OTPOwnerNotFoundError(OTPRepositoryError):
    """The requested OTP owner does not exist."""


# ==========================================
# 2. OWNER-SCOPED OTP REPOSITORY
# ==========================================

class OTPChallengeRepository:

    def __init__(
        self,
        session: Session,
        *,
        pending_registration_id: UUID | None = None,
        user_id: UUID | None = None,
        purpose: str | None = None,
        replacement_destination: str | None = None
    ):

        # Every OTP belongs to exactly one owner.

        if (
            (pending_registration_id is None)
            == (user_id is None)
        ):
            raise OTPRepositoryError(
                "Exactly one OTP owner is required."
            )

        owner_id = (
            pending_registration_id
            if pending_registration_id is not None
            else user_id
        )

        if not isinstance(owner_id, UUID):
            raise OTPRepositoryError(
                "Invalid OTP owner identifier."
            )

        self.session = session
        self.pending_registration_id = (
            pending_registration_id
        )
        self.user_id = user_id

        default_purpose = (
            "registration"
            if pending_registration_id is not None
            else "password_reset"
        )
        self.purpose = default_purpose if purpose is None else purpose

        allowed_purposes = (
            ("registration",)
            if pending_registration_id is not None
            else ("password_reset", "email_change", "phone_change")
        )
        if not isinstance(self.purpose, str) or self.purpose not in allowed_purposes:
            raise OTPRepositoryError("Invalid OTP purpose for owner.")

        if self.purpose in ("email_change", "phone_change"):
            if not isinstance(replacement_destination, str) or not replacement_destination:
                raise OTPRepositoryError("Replacement destination is required.")
            channel = "email" if self.purpose == "email_change" else "sms"
            try:
                # Reuse the core OTP context normalization rules.
                OTPService.validate_context(
                    owner_id, replacement_destination, self.purpose, channel
                )
            except OTPValidationError:
                raise OTPRepositoryError("Invalid replacement destination.") from None
        elif replacement_destination is not None:
            raise OTPRepositoryError("Destination override is not permitted.")

        self._replacement_destination = replacement_destination

        self._owner = None
        self._locked_transaction = None

    # ======================================
    # 3. LOCK THE OTP OWNER
    # ======================================

    def lock_owner(self):

        transaction = self.session.get_transaction()

        if (
            transaction is None
            or not transaction.is_active
            or self.session.in_nested_transaction()
        ):
            raise OTPRepositoryError(
                "An active outer transaction is required."
            )

        if self.pending_registration_id is not None:

            statement = select(
                PendingRegistration
            ).where(
                PendingRegistration.id
                == self.pending_registration_id
            )

        else:

            statement = select(User).where(
                User.id == self.user_id
            )

        statement = (
            statement.with_for_update()
            .execution_options(
                populate_existing=True
            )
        )

        owner = self.session.execute(
            statement
        ).scalar_one_or_none()

        if owner is None:
            raise OTPOwnerNotFoundError(
                "OTP owner is unavailable."
            )

        self._owner = owner
        self._locked_transaction = transaction

        return owner

    def _require_owner_lock(self):

        transaction = self.session.get_transaction()

        if (
            self._owner is None
            or transaction is None
            or transaction is not self._locked_transaction
            or not transaction.is_active
            or self.session.in_nested_transaction()
        ):
            raise OTPRepositoryError(
                "OTP owner must be locked first."
            )

    # ======================================
    # 4. CHANNEL AND OWNER VALIDATION
    # ======================================

    def _validate_channel(self, channel: str):

        if channel not in ("email", "sms"):
            raise OTPRepositoryError(
                "Invalid OTP channel."
            )

        if (
            (self.purpose in ("password_reset", "email_change") and channel != "email")
            or (self.purpose == "phone_change" and channel != "sms")
        ):
            raise OTPRepositoryError("Invalid channel for OTP purpose.")

    def _owner_condition(self):

        if self.pending_registration_id is not None:

            return (
                OTPChallenge.pending_registration_id
                == self.pending_registration_id
            )

        return OTPChallenge.user_id == self.user_id

    def get_destination(self, channel: str) -> str:

        self._require_owner_lock()
        self._validate_channel(channel)

        destination = (
            self._owner.email
            if channel == "email"
            else self._owner.phone_number
        )

        if self.purpose in ("email_change", "phone_change"):
            if self._replacement_destination == destination:
                raise OTPRepositoryError("Replacement destination must differ from current contact.")
            destination = self._replacement_destination

        if (
            not isinstance(destination, str)
            or not destination
        ):
            raise OTPRepositoryError(
                "OTP destination is unavailable."
            )

        return destination

    # ======================================
    # 5. DATABASE CLOCK
    # ======================================

    def database_time(self) -> datetime:

        self._require_owner_lock()

        return self.session.execute(
            text("SELECT clock_timestamp()")
        ).scalar_one()

    # ======================================
    # 6. GET LATEST CHALLENGE
    # ======================================

    def get_latest(
        self,
        channel: str
    ) -> OTPChallenge | None:

        self._require_owner_lock()
        self._validate_channel(channel)

        statement = (
            select(OTPChallenge)
            .where(
                self._owner_condition(),
                OTPChallenge.channel == channel,
                OTPChallenge.purpose == self.purpose
            )
            .order_by(
                OTPChallenge.created_at.desc(),
                OTPChallenge.id.desc()
            )
            .limit(1)
            .with_for_update()
            .execution_options(
                populate_existing=True
            )
        )

        return self.session.execute(
            statement
        ).scalar_one_or_none()

    # ======================================
    # 7. RETRIEVE SPECIFIC CHALLENGE
    # ======================================

    def get_challenge(
        self,
        challenge_id: UUID,
        channel: str
    ) -> OTPChallenge | None:

        self._require_owner_lock()
        self._validate_channel(channel)

        if not isinstance(challenge_id, UUID):
            raise OTPRepositoryError(
                "Invalid OTP challenge identifier."
            )

        statement = (
            select(OTPChallenge)
            .where(
                OTPChallenge.id == challenge_id,
                self._owner_condition(),
                OTPChallenge.channel == channel,
                OTPChallenge.purpose == self.purpose
            )
            .with_for_update()
            .execution_options(
                populate_existing=True
            )
        )

        return self.session.execute(
            statement
        ).scalar_one_or_none()

    # ======================================
    # 8. INVALIDATE UNRESOLVED CHALLENGES
    # ======================================

    def invalidate_open(
        self,
        channel: str,
        now: datetime
    ) -> int:

        self._require_owner_lock()
        self._validate_channel(channel)

        OTPLifecyclePolicy.validate_timestamp(now)

        # Includes expired and exhausted OTPs
        # that have not been consumed or invalidated.

        statement = (
            update(OTPChallenge)
            .where(
                self._owner_condition(),
                OTPChallenge.channel == channel,
                OTPChallenge.purpose == self.purpose,
                OTPChallenge.consumed_at.is_(None),
                OTPChallenge.invalidated_at.is_(None)
            )
            .values(
                invalidated_at=now
            )
            .returning(OTPChallenge.id)
        )

        identifiers = self.session.execute(
            statement
        ).scalars().all()

        self.session.flush()

        return len(identifiers)

    # ======================================
    # 9. CREATE A NEW CHALLENGE
    # ======================================

    def create_challenge(
        self,
        *,
        challenge_id: UUID,
        channel: str,
        otp_digest: str,
        created_at: datetime,
        expires_at: datetime,
        max_attempts: int
    ) -> OTPChallenge:

        self._require_owner_lock()
        self._validate_channel(channel)

        if not isinstance(challenge_id, UUID):
            raise OTPRepositoryError(
                "Invalid OTP challenge identifier."
            )

        if not OTPService.is_valid_digest(otp_digest):
            raise OTPRepositoryError(
                "Invalid protected OTP digest."
            )

        state = OTPChallengeState(
            created_at=created_at,
            expires_at=expires_at,
            failed_attempts=0,
            max_attempts=max_attempts
        )

        OTPLifecyclePolicy.validate_state(state)

        destination = self.get_destination(channel)
        try:
            OTPService.validate_context(challenge_id, destination, self.purpose, channel)
        except OTPValidationError:
            raise OTPRepositoryError("Invalid OTP destination context.") from None

        challenge = OTPChallenge(
            id=challenge_id,
            pending_registration_id=(
                self.pending_registration_id
            ),
            user_id=self.user_id,
            channel=channel,
            purpose=self.purpose,
            destination=destination,
            otp_digest=otp_digest,
            failed_attempts=0,
            max_attempts=max_attempts,
            created_at=created_at,
            expires_at=expires_at,
            consumed_at=None,
            invalidated_at=None
        )

        self.session.add(challenge)
        self.session.flush()

        return challenge


# ==========================================
# 10. AUTOMATED REPOSITORY TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from datetime import timedelta, timezone
    from types import SimpleNamespace
    from unittest.mock import MagicMock
    from uuid import uuid4

    from sqlalchemy.dialects import postgresql


    class OTPChallengeRepositoryTests(
        unittest.TestCase
    ):

        def setUp(self):

            self.session = MagicMock(spec=Session)

            self.transaction = MagicMock()
            self.transaction.is_active = True

            self.session.get_transaction.return_value = (
                self.transaction
            )

            self.session.in_nested_transaction.return_value = (
                False
            )

            self.registration_id = uuid4()

            self.owner = SimpleNamespace(
                email="customer@example.com",
                phone_number="+918123456789"
            )

            self.session.execute.return_value.scalar_one_or_none.return_value = (
                self.owner
            )

            self.repository = OTPChallengeRepository(
                self.session,
                pending_registration_id=(
                    self.registration_id
                )
            )

            self.now = datetime(
                2026, 12, 6, 12, 0,
                tzinfo=timezone.utc
            )

        def compiled_sql(self):

            statement = (
                self.session.execute.call_args.args[0]
            )

            return str(
                statement.compile(
                    dialect=postgresql.dialect()
                )
            )

        def test_exactly_one_owner_required(self):

            with self.assertRaises(OTPRepositoryError):

                OTPChallengeRepository(self.session)

            with self.assertRaises(OTPRepositoryError):

                OTPChallengeRepository(
                    self.session,
                    pending_registration_id=uuid4(),
                    user_id=uuid4()
                )

        def test_invalid_owner_identifier_rejected(self):

            with self.assertRaises(OTPRepositoryError):

                OTPChallengeRepository(
                    self.session,
                    user_id="invalid"
                )

        def test_owner_lock_required(self):

            with self.assertRaises(OTPRepositoryError):

                self.repository.get_latest("email")

            self.session.execute.assert_not_called()

        def test_owner_row_lock(self):

            owner = self.repository.lock_owner()

            self.assertIs(owner, self.owner)

            self.assertIn(
                "FOR UPDATE",
                self.compiled_sql()
            )

        def test_missing_owner_rejected(self):

            self.session.execute.return_value.scalar_one_or_none.return_value = (
                None
            )

            with self.assertRaises(
                OTPOwnerNotFoundError
            ):

                self.repository.lock_owner()

        def test_transaction_required(self):

            self.session.get_transaction.return_value = (
                None
            )

            with self.assertRaises(OTPRepositoryError):

                self.repository.lock_owner()

        def test_transaction_change_requires_new_lock(self):

            self.repository.lock_owner()

            self.session.get_transaction.return_value = (
                MagicMock()
            )

            with self.assertRaises(OTPRepositoryError):

                self.repository.get_latest("email")

        def test_nested_transaction_rejected(self):

            self.session.in_nested_transaction.return_value = (
                True
            )

            with self.assertRaises(OTPRepositoryError):

                self.repository.lock_owner()

        def test_destination_derived_from_owner(self):

            self.repository.lock_owner()

            self.assertEqual(
                self.repository.get_destination("email"),
                "customer@example.com"
            )

            self.assertEqual(
                self.repository.get_destination("sms"),
                "+918123456789"
            )

        def test_password_reset_is_email_only(self):

            repository = OTPChallengeRepository(
                self.session,
                user_id=uuid4()
            )

            repository.lock_owner()

            self.assertEqual(
                repository.purpose,
                "password_reset"
            )

            with self.assertRaises(OTPRepositoryError):

                repository.get_destination("sms")

        def test_latest_challenge_query(self):

            self.repository.lock_owner()
            self.repository.get_latest("email")

            sql = self.compiled_sql()

            self.assertIn("FOR UPDATE", sql)
            self.assertIn("ORDER BY", sql)
            self.assertIn("LIMIT", sql)

            self.assertIn(
                "otp_challenges.pending_registration_id =",
                sql
            )

        def test_challenge_lookup_is_owner_scoped(self):

            self.repository.lock_owner()

            self.repository.get_challenge(
                uuid4(),
                "email"
            )

            sql = self.compiled_sql()

            self.assertIn(
                "otp_challenges.id =",
                sql
            )

            self.assertIn(
                "otp_challenges.pending_registration_id =",
                sql
            )

            self.assertIn("FOR UPDATE", sql)

        def test_invalidation_excludes_terminal_records(self):

            self.repository.lock_owner()

            self.session.execute.return_value.scalars.return_value.all.return_value = [
                uuid4()
            ]

            count = self.repository.invalidate_open(
                "email",
                self.now
            )

            sql = self.compiled_sql()

            self.assertEqual(count, 1)

            self.assertIn(
                "consumed_at IS NULL",
                sql
            )

            self.assertIn(
                "invalidated_at IS NULL",
                sql
            )

            self.session.flush.assert_called_once()

        def test_create_challenge(self):

            self.repository.lock_owner()

            challenge = (
                self.repository.create_challenge(
                    challenge_id=uuid4(),
                    channel="email",
                    otp_digest="a" * 64,
                    created_at=self.now,
                    expires_at=(
                        self.now
                        + timedelta(minutes=5)
                    ),
                    max_attempts=5
                )
            )

            self.assertEqual(
                challenge.pending_registration_id,
                self.registration_id
            )

            self.assertEqual(
                challenge.destination,
                self.owner.email
            )

            self.assertEqual(
                challenge.purpose,
                "registration"
            )

            self.assertEqual(
                challenge.failed_attempts,
                0
            )

            self.assertIsNone(challenge.user_id)
            self.assertIsNone(challenge.consumed_at)

            self.session.add.assert_called_once_with(
                challenge
            )

            self.session.flush.assert_called_once()

        def test_invalid_digest_rejected(self):

            self.repository.lock_owner()

            with self.assertRaises(OTPRepositoryError):

                self.repository.create_challenge(
                    challenge_id=uuid4(),
                    channel="email",
                    otp_digest="invalid",
                    created_at=self.now,
                    expires_at=(
                        self.now
                        + timedelta(minutes=5)
                    ),
                    max_attempts=5
                )

            self.session.add.assert_not_called()

        def test_repository_does_not_commit(self):

            self.repository.lock_owner()
            self.repository.get_latest("email")

            self.session.commit.assert_not_called()
            self.session.rollback.assert_not_called()


        def contact_repository(self, purpose="email_change", destination="replacement@example.com"):
            return OTPChallengeRepository(
                self.session, user_id=uuid4(), purpose=purpose,
                replacement_destination=destination
            )

        def test_email_change_destination(self):
            repo = self.contact_repository()
            repo.lock_owner()
            self.assertEqual(repo.get_destination("email"), "replacement@example.com")
            self.assertEqual(self.owner.email, "customer@example.com")

        def test_phone_change_destination(self):
            repo = self.contact_repository("phone_change", "+918765432109")
            repo.lock_owner()
            self.assertEqual(repo.get_destination("sms"), "+918765432109")
            self.assertEqual(self.owner.phone_number, "+918123456789")

        def test_contact_change_channels(self):
            for purpose, destination, wrong in (
                ("email_change", "replacement@example.com", "sms"),
                ("phone_change", "+918765432109", "email")
            ):
                with self.subTest(purpose=purpose):
                    repo = self.contact_repository(purpose, destination)
                    repo.lock_owner()
                    with self.assertRaises(OTPRepositoryError):
                        repo.get_latest(wrong)

        def test_wrong_owner_purpose(self):
            for purpose in ("password_reset", "email_change", "phone_change", "unknown"):
                with self.subTest(purpose=purpose):
                    with self.assertRaises(OTPRepositoryError):
                        OTPChallengeRepository(self.session, pending_registration_id=uuid4(), purpose=purpose)
            with self.assertRaises(OTPRepositoryError):
                OTPChallengeRepository(self.session, user_id=uuid4(), purpose="registration")

        def test_replacement_required(self):
            for purpose in ("email_change", "phone_change"):
                with self.subTest(purpose=purpose):
                    with self.assertRaises(OTPRepositoryError):
                        OTPChallengeRepository(self.session, user_id=uuid4(), purpose=purpose)

        def test_legacy_destination_override_rejected(self):
            for owner in ({"user_id": uuid4()}, {"pending_registration_id": uuid4()}):
                with self.assertRaises(OTPRepositoryError):
                    OTPChallengeRepository(self.session, **owner, replacement_destination="replacement@example.com")

        def test_noncanonical_replacement_rejected(self):
            for purpose, destination in (
                ("email_change", "REPLACEMENT@EXAMPLE.COM"),
                ("email_change", "not-an-email"),
                ("phone_change", "invalid-number")
            ):
                with self.subTest(purpose=purpose, destination=destination):
                    with self.assertRaises(OTPRepositoryError):
                        self.contact_repository(purpose, destination)

        def test_current_destination_rejected(self):
            repo = self.contact_repository(destination=self.owner.email)
            repo.lock_owner()
            with self.assertRaises(OTPRepositoryError):
                repo.get_destination("email")

        def test_contact_queries_are_purpose_and_owner_scoped(self):
            repo = self.contact_repository()
            repo.lock_owner()
            self.session.execute.return_value.scalars.return_value.all.return_value = []
            for operation in (
                lambda: repo.get_latest("email"),
                lambda: repo.get_challenge(uuid4(), "email"),
                lambda: repo.invalidate_open("email", self.now)
            ):
                operation()
                compiled = self.session.execute.call_args.args[0].compile(dialect=postgresql.dialect())
                self.assertIn("otp_challenges.purpose =", str(compiled))
                self.assertIn("otp_challenges.user_id =", str(compiled))
                self.assertIn("email_change", compiled.params.values())
                self.assertIn(repo.user_id, compiled.params.values())

        def test_create_contact_challenge(self):
            repo = self.contact_repository()
            repo.lock_owner()
            challenge = repo.create_challenge(
                challenge_id=uuid4(), channel="email", otp_digest="a" * 64,
                created_at=self.now, expires_at=self.now + timedelta(minutes=5),
                max_attempts=5
            )
            self.assertEqual(challenge.purpose, "email_change")
            self.assertEqual(challenge.destination, "replacement@example.com")
            self.assertEqual(challenge.user_id, repo.user_id)
            self.assertIsNone(challenge.pending_registration_id)
            self.session.add.assert_called_once_with(challenge)
            self.session.commit.assert_not_called()


    unittest.main(verbosity=2)