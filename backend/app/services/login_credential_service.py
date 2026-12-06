# DOCUFLOW AI - LOGIN CREDENTIAL VERIFICATION

import secrets

from dataclasses import dataclass, field
from threading import BoundedSemaphore
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.model_registry import User

from .database_connection import DatabaseConnection
from .auth_config import AuthSettings

from .email_service import (
    normalize_email,
    EmailValidationError
)

from .password_service import PasswordService

from .rate_limit_service import (
    RateLimitService,
    RateLimitRequest
)


# ==========================================
# 1. CUSTOM EXCEPTIONS
# ==========================================

class LoginCredentialError(RuntimeError):
    """Login credential verification failed."""


class InvalidLoginCredentials(LoginCredentialError):
    """Generic invalid login response."""


class LoginBusyError(LoginCredentialError):
    """Password verification capacity is exhausted."""


class LoginRateLimitError(LoginCredentialError):

    def __init__(self, retry_after_seconds: int):

        super().__init__(
            "Too many login requests."
        )

        self.retry_after_seconds = retry_after_seconds


# ==========================================
# 2. INTERNAL CREDENTIAL PROOF
# ==========================================

@dataclass(frozen=True)
class LoginCredentialProof:

    user_id: UUID

    email: str = field(repr=False)

    password_hash: str = field(repr=False)


# ==========================================
# 3. LOGIN CREDENTIAL SERVICE
# ==========================================

class LoginCredentialService:

    def __init__(
        self,
        database: DatabaseConnection,
        settings: AuthSettings,
        rate_limiter: RateLimitService,
        hash_slots: BoundedSemaphore | None = None
    ):

        if not isinstance(settings, AuthSettings):

            raise LoginCredentialError(
                "Invalid authentication settings."
            )

        self._database = database

        self._rate_limiter = rate_limiter

        self._passwords = PasswordService()

        self._hash_slots = (
            hash_slots
            if hash_slots is not None
            else BoundedSemaphore(
                settings.password_hash_concurrency
            )
        )

        # Generate one dummy Argon2id hash when
        # the service instance is initialized.
        #
        # Never generate a new dummy hash for
        # every unsuccessful login request.

        self._dummy_hash = (
            self._passwords.hash_password(
                secrets.token_urlsafe(32)
            )
        )

    # ======================================
    # 4. GENERIC INVALID LOGIN RESPONSE
    # ======================================

    @staticmethod
    def _invalid_credentials():

        return InvalidLoginCredentials(
            "Invalid email or password."
        )

    # ======================================
    # 5. RATE LIMIT RESERVATION
    # ======================================

    def _reserve(
        self,
        requests: list[RateLimitRequest]
    ) -> None:

        decision = self._rate_limiter.reserve(
            requests
        )

        if not decision.allowed:

            raise LoginRateLimitError(
                decision.retry_after_seconds
            )

    # ======================================
    # 6. ACCOUNT ELIGIBILITY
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
    # 7. CONTROLLED PASSWORD VERIFICATION
    # ======================================

    def _verify_password(
        self,
        password: str,
        password_hash: str
    ) -> bool:

        acquired = self._hash_slots.acquire(
            blocking=False
        )

        if not acquired:

            raise LoginBusyError(
                "Login is temporarily busy."
            )

        try:

            return self._passwords.verify_password(
                password,
                password_hash
            )

        finally:

            self._hash_slots.release()

    # ======================================
    # 8. VERIFY LOGIN CREDENTIALS
    # ======================================

    def authenticate(
        self,
        *,
        email: str,
        password: str,
        client_ip: str
    ) -> LoginCredentialProof:

        # Count requests even when the supplied
        # email address is invalid.

        self._reserve([
            RateLimitRequest(
                "login_ip",
                client_ip
            )
        ])

        try:

            normalized_email = normalize_email(
                email
            )

        except EmailValidationError:

            raise self._invalid_credentials() from None

        # Reserve the email quota independently.

        self._reserve([
            RateLimitRequest(
                "login_email",
                normalized_email
            )
        ])

        with self._database.transaction() as session:

            statement = select(User).where(
                User.email == normalized_email
            )

            user = session.execute(
                statement
            ).scalar_one_or_none()

            proof = None

            if self._is_eligible(user):

                proof = LoginCredentialProof(
                    user_id=user.id,
                    email=user.email,
                    password_hash=user.password_hash
                )

        # Expensive Argon2id verification occurs
        # outside the database transaction.

        candidate_hash = (
            proof.password_hash
            if proof is not None
            else self._dummy_hash
        )

        password_matches = self._verify_password(
            password,
            candidate_hash
        )

        # Even an accidental match against the
        # dummy hash must never authenticate anyone.

        if proof is None or not password_matches:

            raise self._invalid_credentials()

        # Internal proof only. This is NOT an
        # access token or an authenticated session.

        return proof

    # ======================================
    # 9. REVALIDATE BEFORE SESSION CREATION
    # ======================================

    def lock_verified_user(
        self,
        session: Session,
        proof: LoginCredentialProof
    ) -> User:

        if not isinstance(
            proof,
            LoginCredentialProof
        ):

            raise self._invalid_credentials()

        transaction = session.get_transaction()

        if (
            transaction is None
            or not transaction.is_active
            or session.in_nested_transaction()
        ):

            raise LoginCredentialError(
                "An active outer transaction is required."
            )

        statement = (
            select(User)
            .where(User.id == proof.user_id)
            .with_for_update()
            .execution_options(
                populate_existing=True
            )
        )

        user = session.execute(
            statement
        ).scalar_one_or_none()

        # Prevent session issuance if the account
        # was disabled or its credentials changed
        # after password verification.

        if (
            not self._is_eligible(user)
            or user.email != proof.email
            or user.password_hash != proof.password_hash
        ):

            raise self._invalid_credentials()

        return user


# ==========================================
# 10. AUTOMATED SERVICE TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from datetime import datetime, timezone
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch
    from uuid import uuid4

    from pydantic import SecretStr
    from sqlalchemy.dialects import postgresql

    from .rate_limit_service import RateLimitDecision


    class LoginCredentialServiceTests(
        unittest.TestCase
    ):

        @classmethod
        def setUpClass(cls):

            cls.password = (
                "Synthetic-Secure-Password-2026!"
            )

            cls.password_hash = (
                PasswordService().hash_password(
                    cls.password
                )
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

            self.service = LoginCredentialService(
                database=self.database,
                settings=self.settings,
                rate_limiter=self.rate_limiter
            )

            self.transaction = (
                self.database.transaction.return_value
            )

            self.transaction.__exit__.return_value = False

            self.session = (
                self.transaction.__enter__.return_value
            )

            now = datetime.now(timezone.utc)

            self.user = SimpleNamespace(
                id=uuid4(),
                email="customer@example.com",
                phone_number="+918123456789",
                password_hash=self.password_hash,
                email_verified_at=now,
                phone_verified_at=now,
                is_active=True
            )

            self.session.execute.return_value.scalar_one_or_none.return_value = (
                self.user
            )

            self.session.get_transaction.return_value.is_active = (
                True
            )

            self.session.in_nested_transaction.return_value = (
                False
            )

        def login(self, **overrides):

            arguments = {
                "email": "customer@example.com",
                "password": self.password,
                "client_ip": "192.0.2.10"
            }

            arguments.update(overrides)

            return self.service.authenticate(
                **arguments
            )

        def test_correct_credentials(self):

            proof = self.login()

            self.assertEqual(
                proof.user_id,
                self.user.id
            )

            self.assertEqual(
                proof.email,
                self.user.email
            )

            self.assertEqual(
                proof.password_hash,
                self.password_hash
            )

        def test_email_normalization(self):

            proof = self.login(
                email="CUSTOMER@EXAMPLE.COM"
            )

            self.assertEqual(
                proof.email,
                "customer@example.com"
            )

            calls = (
                self.rate_limiter.reserve.call_args_list
            )

            self.assertEqual(
                calls[1].args[0],
                [
                    RateLimitRequest(
                        "login_email",
                        "customer@example.com"
                    )
                ]
            )

        def test_incorrect_password_rejected(self):

            with self.assertRaises(
                InvalidLoginCredentials
            ) as captured:

                self.login(
                    password="Incorrect-Password-2026!"
                )

            self.assertEqual(
                str(captured.exception),
                "Invalid email or password."
            )

        def test_unknown_account_uses_dummy_hash(self):

            self.session.execute.return_value.scalar_one_or_none.return_value = (
                None
            )

            with patch.object(
                self.service,
                "_verify_password",
                return_value=True
            ) as verify:

                with self.assertRaises(
                    InvalidLoginCredentials
                ):

                    self.login()

                verify.assert_called_once_with(
                    self.password,
                    self.service._dummy_hash
                )

        def test_inactive_account_rejected(self):

            self.user.is_active = False

            with self.assertRaises(
                InvalidLoginCredentials
            ):

                self.login()

        def test_unverified_account_rejected(self):

            self.user.phone_verified_at = None

            with self.assertRaises(
                InvalidLoginCredentials
            ):

                self.login()

        def test_invalid_email_consumes_ip_quota(self):

            with self.assertRaises(
                InvalidLoginCredentials
            ):

                self.login(email="invalid-email")

            self.rate_limiter.reserve.assert_called_once_with([
                RateLimitRequest(
                    "login_ip",
                    "192.0.2.10"
                )
            ])

            self.database.transaction.assert_not_called()

        def test_ip_rate_limit_blocks_login(self):

            self.rate_limiter.reserve.return_value = (
                RateLimitDecision(
                    allowed=False,
                    retry_after_seconds=30
                )
            )

            with self.assertRaises(
                LoginRateLimitError
            ) as captured:

                self.login()

            self.assertEqual(
                captured.exception.retry_after_seconds,
                30
            )

            self.database.transaction.assert_not_called()

        def test_email_rate_limit_blocks_login(self):

            self.rate_limiter.reserve.side_effect = [
                RateLimitDecision(allowed=True),
                RateLimitDecision(
                    allowed=False,
                    retry_after_seconds=60
                )
            ]

            with self.assertRaises(
                LoginRateLimitError
            ):

                self.login()

            self.database.transaction.assert_not_called()

        def test_verification_outside_transaction(self):

            original_verify = (
                self.service._verify_password
            )

            def check_verification(password, password_hash):

                self.transaction.__exit__.assert_called_once_with(
                    None, None, None
                )

                return original_verify(
                    password,
                    password_hash
                )

            with patch.object(
                self.service,
                "_verify_password",
                side_effect=check_verification
            ):

                self.login()

        def test_password_verification_capacity(self):

            slots = self.settings.password_hash_concurrency

            for _ in range(slots):

                self.assertTrue(
                    self.service._hash_slots.acquire(
                        blocking=False
                    )
                )

            try:

                with self.assertRaises(LoginBusyError):

                    self.login()

            finally:

                for _ in range(slots):

                    self.service._hash_slots.release()

        def test_lock_verified_user(self):

            proof = self.login()

            user = self.service.lock_verified_user(
                self.session,
                proof
            )

            self.assertIs(user, self.user)

            statement = (
                self.session.execute.call_args.args[0]
            )

            sql = str(
                statement.compile(
                    dialect=postgresql.dialect()
                )
            )

            self.assertIn("FOR UPDATE", sql)

        def test_changed_password_rejected(self):

            proof = self.login()

            self.user.password_hash = (
                PasswordService().hash_password(
                    "New-Synthetic-Password-2026!"
                )
            )

            with self.assertRaises(
                InvalidLoginCredentials
            ):

                self.service.lock_verified_user(
                    self.session,
                    proof
                )

        def test_account_disabled_after_verification(self):

            proof = self.login()

            self.user.is_active = False

            with self.assertRaises(
                InvalidLoginCredentials
            ):

                self.service.lock_verified_user(
                    self.session,
                    proof
                )

        def test_active_transaction_required(self):

            proof = self.login()

            self.session.get_transaction.return_value = (
                None
            )

            with self.assertRaises(
                LoginCredentialError
            ):

                self.service.lock_verified_user(
                    self.session,
                    proof
                )

        def test_credential_proof_hides_sensitive_values(self):

            proof = self.login()

            self.assertNotIn(
                self.password_hash,
                repr(proof)
            )

            self.assertNotIn(
                self.user.email,
                repr(proof)
            )

            self.assertFalse(
                hasattr(proof, "password")
            )

            self.assertFalse(
                hasattr(proof, "access_token")
            )


    unittest.main(verbosity=2)