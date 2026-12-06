# DOCUFLOW AI - VERIFIED ACCOUNT CREATION SERVICE

from dataclasses import dataclass
from datetime import datetime
from threading import BoundedSemaphore
from uuid import UUID, uuid4

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.db.model_registry import (
    User,
    PendingRegistration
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


# ==========================================
# 1. CUSTOM EXCEPTIONS
# ==========================================

class AccountCreationError(RuntimeError):
    """Account creation could not be completed."""


class AccountCreationUnavailable(AccountCreationError):
    """Registration cannot be completed."""


class AccountCreationPasswordError(AccountCreationError):
    """Invalid account password."""


class AccountCreationBusyError(AccountCreationError):
    """Password hashing capacity is temporarily exhausted."""


class AccountCreationConflict(AccountCreationError):
    """Account creation conflicts with an existing account."""


# ==========================================
# 2. ACCOUNT CREATION RESULT
# ==========================================

@dataclass(frozen=True)
class AccountCreationResult:

    user_id: UUID
    created_at: datetime
    is_active: bool


# ==========================================
# 3. ACCOUNT CREATION SERVICE
# ==========================================

class AccountCreationService:

    def __init__(
        self,
        database: DatabaseConnection,
        settings: AuthSettings,
        hash_slots: BoundedSemaphore | None = None
    ):

        if not isinstance(settings, AuthSettings):
            raise AccountCreationError(
                "Invalid authentication settings."
            )

        self._database = database
        self._settings = settings
        self._tokens = TokenService()
        self._passwords = PasswordService()

        # Use shared application hashing capacity
        # when supplied. Otherwise create a local
        # semaphore for standalone usage.

        self._hash_slots = (
            hash_slots
            if hash_slots is not None
            else BoundedSemaphore(
                settings.password_hash_concurrency
            )
        )

    # ======================================
    # 4. PROTECT REGISTRATION TOKEN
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

            raise AccountCreationUnavailable(
                "Registration cannot be completed."
            ) from None

    # ======================================
    # 5. LOAD PENDING REGISTRATION
    # ======================================

    @staticmethod
    def _load_registration(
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

        if registration is None:

            raise AccountCreationUnavailable(
                "Registration cannot be completed."
            )

        return registration

    # ======================================
    # 6. DATABASE CLOCK
    # ======================================

    @staticmethod
    def _database_time(
        session: Session
    ) -> datetime:

        return session.execute(
            text("SELECT clock_timestamp()")
        ).scalar_one()

    # ======================================
    # 7. REGISTRATION ELIGIBILITY
    # ======================================

    @staticmethod
    def _validate_registration(
        registration: PendingRegistration,
        now: datetime
    ) -> None:

        if (
            registration.consumed_at is not None
            or now < registration.created_at
            or now >= registration.expires_at
            or registration.email_verified_at is None
            or registration.phone_verified_at is None
        ):

            raise AccountCreationUnavailable(
                "Registration cannot be completed."
            )

        if not (
            registration.created_at
            <= registration.email_verified_at
            <= registration.phone_verified_at
            <= now
            < registration.expires_at
        ):

            raise AccountCreationUnavailable(
                "Registration cannot be completed."
            )

    # ======================================
    # 8. CAPTURE REGISTRATION STATE
    # ======================================

    @staticmethod
    def _registration_snapshot(
        registration: PendingRegistration
    ) -> tuple:

        return (
            registration.id,
            registration.full_name,
            registration.email,
            registration.phone_number,
            registration.email_verified_at,
            registration.phone_verified_at,
            registration.created_at,
            registration.expires_at
        )

    # ======================================
    # 9. CONTROLLED PASSWORD HASHING
    # ======================================

    def _hash_password(
        self,
        password: str
    ) -> str:

        if not self._hash_slots.acquire(
            blocking=False
        ):

            raise AccountCreationBusyError(
                "Account creation is temporarily busy."
            )

        try:

            return self._passwords.hash_password(
                password
            )

        except PasswordValidationError:

            raise AccountCreationPasswordError(
                "Password does not meet security requirements."
            ) from None

        except PasswordHashingError:

            raise AccountCreationError(
                "Unable to protect account password."
            ) from None

        finally:

            self._hash_slots.release()

    # ======================================
    # 10. ATOMIC ACCOUNT CREATION
    # ======================================

    def create_account(
        self,
        *,
        registration_token: str,
        password: str
    ) -> AccountCreationResult:

        token_hash = self._hash_registration_token(
            registration_token
        )

        # Validate eligibility before expensive hashing.

        with self._database.transaction() as session:

            registration = self._load_registration(
                session,
                token_hash
            )

            now = self._database_time(session)

            self._validate_registration(
                registration,
                now
            )

            snapshot = self._registration_snapshot(
                registration
            )

        # Perform Argon2id outside database transactions.

        password_hash = self._hash_password(
            password
        )

        user_id = uuid4()

        try:

            with self._database.transaction() as session:

                registration = self._load_registration(
                    session,
                    token_hash,
                    lock=True
                )

                now = self._database_time(session)

                self._validate_registration(
                    registration,
                    now
                )

                if (
                    self._registration_snapshot(
                        registration
                    ) != snapshot
                ):

                    raise AccountCreationUnavailable(
                        "Registration cannot be completed."
                    )

                # Never overwrite an existing account.
                # PostgreSQL enforces contact uniqueness.

                user = User(
                    id=user_id,
                    full_name=registration.full_name,
                    email=registration.email,
                    phone_number=registration.phone_number,
                    password_hash=password_hash,
                    email_verified_at=(
                        registration.email_verified_at
                    ),
                    phone_verified_at=(
                        registration.phone_verified_at
                    ),
                    is_active=True,
                    created_at=now,
                    updated_at=now
                )

                session.add(user)
                session.flush()

                # Consume registration permanently.

                registration.consumed_at = now

                session.flush()

        except IntegrityError as exc:

            sqlstate = getattr(
                exc.orig,
                "sqlstate",
                None
            )

            diagnostics = getattr(
                exc.orig,
                "diag",
                None
            )

            constraint = getattr(
                diagnostics,
                "constraint_name",
                None
            )

            if (
                sqlstate == "23505"
                and constraint in (
                    "uq_users_email",
                    "uq_users_phone_number"
                )
            ):

                raise AccountCreationConflict(
                    "Registration cannot be completed."
                ) from None

            raise AccountCreationError(
                "Unable to create account."
            ) from None

        return AccountCreationResult(
            user_id=user_id,
            created_at=now,
            is_active=True
        )


# ==========================================
# 11. AUTOMATED SERVICE TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from datetime import timedelta, timezone
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch

    from pydantic import SecretStr


    class AccountCreationServiceTests(unittest.TestCase):

        def setUp(self):

            self.database = MagicMock()

            self.settings = AuthSettings(
                otp_secret_key=SecretStr("a" * 64)
            )

            self.service = AccountCreationService(
                database=self.database,
                settings=self.settings
            )

            self.transaction = (
                self.database.transaction.return_value
            )

            self.transaction.__exit__.return_value = False

            self.session = (
                self.transaction.__enter__.return_value
            )

            self.now = datetime(
                2026, 12, 6, 12, 0,
                tzinfo=timezone.utc
            )

            self.token = "a" * 64

            self.password = (
                "Synthetic-Secure-Password-2026!"
            )

            self.registration = SimpleNamespace(
                id=uuid4(),
                full_name="Synthetic Test User",
                email="customer@example.com",
                phone_number="+918123456789",
                created_at=self.now - timedelta(minutes=5),
                expires_at=self.now + timedelta(minutes=25),
                email_verified_at=self.now - timedelta(minutes=3),
                phone_verified_at=self.now - timedelta(minutes=1),
                consumed_at=None
            )

            lookup_patch = patch.object(
                self.service,
                "_load_registration",
                return_value=self.registration
            )

            self.lookup = lookup_patch.start()
            self.addCleanup(lookup_patch.stop)

            clock_patch = patch.object(
                self.service,
                "_database_time",
                return_value=self.now
            )

            clock_patch.start()
            self.addCleanup(clock_patch.stop)

        def create(self, **overrides):

            arguments = {
                "registration_token": self.token,
                "password": self.password
            }

            arguments.update(overrides)

            return self.service.create_account(
                **arguments
            )

        def stored_user(self):

            return self.session.add.call_args.args[0]

        def test_successful_account_creation(self):

            result = self.create()
            user = self.stored_user()

            self.assertIsInstance(user, User)
            self.assertEqual(user.id, result.user_id)

            self.assertTrue(user.is_active)
            self.assertTrue(result.is_active)

            self.assertEqual(
                user.full_name,
                self.registration.full_name
            )

            self.assertEqual(
                user.email,
                self.registration.email
            )

            self.assertEqual(
                user.phone_number,
                self.registration.phone_number
            )

            self.assertEqual(result.created_at, self.now)

        def test_password_is_protected(self):

            self.create()
            user = self.stored_user()

            self.assertNotEqual(
                user.password_hash,
                self.password
            )

            self.assertTrue(
                PasswordService().verify_password(
                    self.password,
                    user.password_hash
                )
            )

            self.assertTrue(
                PasswordService.is_supported_hash(
                    user.password_hash
                )
            )

        def test_verification_timestamps_preserved(self):

            self.create()
            user = self.stored_user()

            self.assertEqual(
                user.email_verified_at,
                self.registration.email_verified_at
            )

            self.assertEqual(
                user.phone_verified_at,
                self.registration.phone_verified_at
            )

        def test_registration_token_consumed(self):

            self.create()

            self.assertEqual(
                self.registration.consumed_at,
                self.now
            )

            self.assertEqual(
                self.session.flush.call_count,
                2
            )

        def test_registration_token_cannot_be_reused(self):

            self.create()

            with self.assertRaises(AccountCreationUnavailable):
                self.create()

            self.session.add.assert_called_once()

        def test_unverified_email_rejected(self):

            self.registration.email_verified_at = None

            with self.assertRaises(AccountCreationUnavailable):
                self.create()

            self.session.add.assert_not_called()

        def test_unverified_phone_rejected(self):

            self.registration.phone_verified_at = None

            with self.assertRaises(AccountCreationUnavailable):
                self.create()

            self.session.add.assert_not_called()

        def test_expired_registration_rejected(self):

            self.registration.expires_at = self.now

            with self.assertRaises(AccountCreationUnavailable):
                self.create()

        def test_invalid_registration_token_rejected(self):

            with self.assertRaises(AccountCreationUnavailable):
                self.create(registration_token="invalid")

            self.database.transaction.assert_not_called()

        def test_invalid_password_rejected(self):

            with self.assertRaises(AccountCreationPasswordError):
                self.create(password="short")

            self.session.add.assert_not_called()
            self.assertIsNone(self.registration.consumed_at)

        def test_invalid_verification_order_rejected(self):

            self.registration.phone_verified_at = (
                self.now - timedelta(minutes=4)
            )

            with self.assertRaises(AccountCreationUnavailable):
                self.create()

        def test_invalid_registration_does_not_hash_password(self):

            self.registration.email_verified_at = None

            with patch.object(
                self.service,
                "_hash_password"
            ) as hash_password:

                with self.assertRaises(AccountCreationUnavailable):
                    self.create()

                hash_password.assert_not_called()

        def test_hashing_occurs_outside_transaction(self):

            original_hash = self.service._hash_password

            def check_hash(password):

                self.assertEqual(
                    self.transaction.__exit__.call_count,
                    1
                )

                return original_hash(password)

            with patch.object(
                self.service,
                "_hash_password",
                side_effect=check_hash
            ):
                self.create()

        def test_registration_revalidated_under_lock(self):

            self.create()

            self.assertEqual(self.lookup.call_count, 2)
            self.assertTrue(self.lookup.call_args.kwargs["lock"])

        def test_changed_registration_rejected(self):

            changed = SimpleNamespace(
                **vars(self.registration)
            )

            changed.email = "different@example.com"

            self.lookup.side_effect = [
                self.registration,
                changed
            ]

            with self.assertRaises(AccountCreationUnavailable):
                self.create()

            self.session.add.assert_not_called()

        def test_password_hashing_capacity_limit(self):

            slots = self.settings.password_hash_concurrency

            for _ in range(slots):

                self.assertTrue(
                    self.service._hash_slots.acquire(
                        blocking=False
                    )
                )

            try:

                with self.assertRaises(AccountCreationBusyError):
                    self.create()

            finally:

                for _ in range(slots):
                    self.service._hash_slots.release()

        def test_duplicate_email_conflict(self):

            original = Exception(
                "SYNTHETIC_PRIVATE_DATABASE_ERROR"
            )

            original.sqlstate = "23505"

            original.diag = SimpleNamespace(
                constraint_name="uq_users_email"
            )

            self.session.flush.side_effect = IntegrityError(
                "synthetic statement",
                {},
                original
            )

            with self.assertRaises(
                AccountCreationConflict
            ) as captured:

                self.create()

            self.assertNotIn(
                "SYNTHETIC_PRIVATE_DATABASE_ERROR",
                str(captured.exception)
            )

            self.assertIsNone(self.registration.consumed_at)

        def test_duplicate_phone_conflict(self):

            original = Exception(
                "Synthetic duplicate phone"
            )

            original.sqlstate = "23505"

            original.diag = SimpleNamespace(
                constraint_name="uq_users_phone_number"
            )

            self.session.flush.side_effect = IntegrityError(
                "synthetic statement",
                {},
                original
            )

            with self.assertRaises(AccountCreationConflict):
                self.create()

        def test_commit_failure_does_not_return_account(self):

            self.transaction.__exit__.side_effect = [
                False,
                RuntimeError("Synthetic commit failure")
            ]

            with self.assertRaises(RuntimeError):
                self.create()

        def test_result_excludes_sensitive_information(self):

            result = self.create()

            self.assertFalse(hasattr(result, "password"))
            self.assertFalse(hasattr(result, "password_hash"))
            self.assertFalse(hasattr(result, "registration_token"))

            self.assertNotIn(
                self.password,
                repr(result)
            )

        # ==================================
        # SHARED HASHING CAPACITY TEST
        # ==================================

        def test_shared_hashing_capacity(self):

            shared_slots = BoundedSemaphore(1)

            first_service = AccountCreationService(
                database=self.database,
                settings=self.settings,
                hash_slots=shared_slots
            )

            second_service = AccountCreationService(
                database=self.database,
                settings=self.settings,
                hash_slots=shared_slots
            )

            self.assertIs(
                first_service._hash_slots,
                shared_slots
            )

            self.assertIs(
                second_service._hash_slots,
                shared_slots
            )

            self.assertTrue(
                shared_slots.acquire(blocking=False)
            )

            try:

                for service in (
                    first_service,
                    second_service
                ):

                    with self.assertRaises(
                        AccountCreationBusyError
                    ):

                        service._hash_password(
                            self.password
                        )

            finally:

                shared_slots.release()

            # Hashing must work again after
            # shared capacity becomes available.

            protected = first_service._hash_password(
                self.password
            )

            self.assertTrue(
                PasswordService().verify_password(
                    self.password,
                    protected
                )
            )

            # Ensure successful hashing released
            # the shared semaphore correctly.

            self.assertTrue(
                shared_slots.acquire(blocking=False)
            )

            shared_slots.release()


    unittest.main(verbosity=2)