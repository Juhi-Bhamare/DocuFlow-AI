# DOCUFLOW AI - PENDING REGISTRATION SERVICE

import unicodedata

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import text

from backend.app.db.model_registry import (
    PendingRegistration
)

from .database_connection import DatabaseConnection

from .auth_config import AuthSettings

from .email_service import (
    normalize_email,
    EmailValidationError
)

from .phone_service import (
    normalize_phone_number,
    PhoneValidationError
)

from .token_service import (
    TokenService,
    TokenPurpose
)

from .rate_limit_service import (
    RateLimitService,
    RateLimitRequest
)


# ==========================================
# 1. REGISTRATION CONFIGURATION
# ==========================================

MAX_FULL_NAME_LENGTH = 120

MAX_RAW_NAME_LENGTH = 512


# ==========================================
# 2. CUSTOM EXCEPTIONS
# ==========================================

class PendingRegistrationError(RuntimeError):
    """Pending registration could not be completed."""


class RegistrationValidationError(ValueError):
    """Invalid registration input."""


class RegistrationRateLimitError(
    PendingRegistrationError
):

    def __init__(self, retry_after_seconds: int):

        super().__init__(
            "Too many registration requests."
        )

        self.retry_after_seconds = (
            retry_after_seconds
        )


# ==========================================
# 3. SAFE REGISTRATION RESPONSE
# ==========================================

@dataclass(frozen=True)
class PendingRegistrationResult:

    registration_id: UUID

    expires_at: datetime

    registration_token: str = field(repr=False)


# ==========================================
# 4. FULL NAME VALIDATION
# ==========================================

def normalize_full_name(full_name: str) -> str:

    if (
        not isinstance(full_name, str)
        or not full_name
        or len(full_name) > MAX_RAW_NAME_LENGTH
    ):

        raise RegistrationValidationError(
            "Invalid full name."
        )

    # Reject control characters, hidden formatting
    # characters and invalid Unicode surrogates.

    if any(
        unicodedata.category(character).startswith("C")
        for character in full_name
    ):

        raise RegistrationValidationError(
            "Invalid full name."
        )

    normalized = unicodedata.normalize(
        "NFC",
        full_name
    )

    # Remove surrounding whitespace and collapse
    # repeated spaces within a name.

    normalized = " ".join(
        normalized.split()
    )

    if not (
        1 <= len(normalized)
        <= MAX_FULL_NAME_LENGTH
    ):

        raise RegistrationValidationError(
            "Invalid full name length."
        )

    # Require at least one Unicode letter.

    if not any(
        character.isalpha()
        for character in normalized
    ):

        raise RegistrationValidationError(
            "Full name must contain letters."
        )

    return normalized


# ==========================================
# 5. PENDING REGISTRATION SERVICE
# ==========================================

class PendingRegistrationService:

    def __init__(
        self,
        database: DatabaseConnection,
        settings: AuthSettings,
        rate_limiter: RateLimitService
    ):

        if not isinstance(settings, AuthSettings):

            raise PendingRegistrationError(
                "Invalid authentication settings."
            )

        self._database = database

        self._settings = settings

        self._rate_limiter = rate_limiter

        self._tokens = TokenService()

    # ======================================
    # 6. RATE LIMIT RESERVATION
    # ======================================

    def _reserve(
        self,
        requests: list[RateLimitRequest]
    ) -> None:

        decision = self._rate_limiter.reserve(
            requests
        )

        if not decision.allowed:

            raise RegistrationRateLimitError(
                decision.retry_after_seconds
            )

    # ======================================
    # 7. VALIDATE REGISTRATION DETAILS
    # ======================================

    @staticmethod
    def _validate_details(
        full_name: str,
        email: str,
        phone_number: str
    ) -> tuple[str, str, str]:

        normalized_name = normalize_full_name(
            full_name
        )

        try:

            normalized_email = normalize_email(
                email
            )

        except EmailValidationError:

            raise RegistrationValidationError(
                "Invalid email address."
            ) from None

        try:

            normalized_phone = (
                normalize_phone_number(
                    phone_number
                )
            )

        except PhoneValidationError:

            raise RegistrationValidationError(
                "Invalid mobile number."
            ) from None

        return (
            normalized_name,
            normalized_email,
            normalized_phone
        )

    # ======================================
    # 8. START PENDING REGISTRATION
    # ======================================

    def start_registration(
        self,
        *,
        full_name: str,
        email: str,
        phone_number: str,
        client_ip: str
    ) -> PendingRegistrationResult:

        # Count requests from this IP even if
        # registration details are invalid.

        self._reserve([
            RateLimitRequest(
                "registration_ip",
                client_ip
            )
        ])

        (
            normalized_name,
            normalized_email,
            normalized_phone
        ) = self._validate_details(
            full_name,
            email,
            phone_number
        )

        # Reserve both contact quotas atomically.

        self._reserve([
            RateLimitRequest(
                "registration_email",
                normalized_email
            ),
            RateLimitRequest(
                "registration_phone",
                normalized_phone
            )
        ])

        # Generate an opaque registration credential.

        registration_id = uuid4()

        registration_token = (
            self._tokens.generate_token()
        )

        registration_token_hash = (
            self._tokens.hash_token(
                registration_token,
                TokenPurpose.REGISTRATION
            )
        )

        # Create a pending registration regardless
        # of whether the contact already belongs
        # to an existing account.
        #
        # Account uniqueness will be enforced
        # during final account creation.
        #
        # This avoids exposing account existence
        # through this registration endpoint.

        with self._database.transaction() as session:

            now = session.execute(
                text("SELECT clock_timestamp()")
            ).scalar_one()

            expires_at = now + timedelta(
                seconds=(
                    self._settings
                    .registration_lifetime_seconds
                )
            )

            registration = PendingRegistration(
                id=registration_id,
                registration_token_hash=(
                    registration_token_hash
                ),
                full_name=normalized_name,
                email=normalized_email,
                phone_number=normalized_phone,
                email_verified_at=None,
                phone_verified_at=None,
                created_at=now,
                expires_at=expires_at,
                consumed_at=None
            )

            session.add(registration)

            session.flush()

        # Return the original token only after
        # the transaction commits successfully.

        return PendingRegistrationResult(
            registration_id=registration_id,
            registration_token=registration_token,
            expires_at=expires_at
        )


# ==========================================
# 9. AUTOMATED SERVICE TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from datetime import timezone
    from unittest.mock import MagicMock

    from pydantic import SecretStr

    from .rate_limit_service import (
        RateLimitDecision
    )


    class PendingRegistrationServiceTests(
        unittest.TestCase
    ):

        def setUp(self):

            self.database = MagicMock()

            self.rate_limiter = MagicMock()

            self.rate_limiter.reserve.return_value = (
                RateLimitDecision(allowed=True)
            )

            self.settings = AuthSettings(
                otp_secret_key=SecretStr("a" * 64)
            )

            self.service = PendingRegistrationService(
                database=self.database,
                settings=self.settings,
                rate_limiter=self.rate_limiter
            )

            self.transaction = (
                self.database.transaction.return_value
            )

            self.transaction.__exit__.return_value = (
                False
            )

            self.session = (
                self.transaction.__enter__.return_value
            )

            self.now = datetime(
                2026, 12, 6, 12, 0,
                tzinfo=timezone.utc
            )

            self.session.execute.return_value.scalar_one.return_value = (
                self.now
            )

        def register(self, **overrides):

            arguments = {
                "full_name": "Synthetic Test User",
                "email": "customer@example.com",
                "phone_number": "+918123456789",
                "client_ip": "192.0.2.10"
            }

            arguments.update(overrides)

            return self.service.start_registration(
                **arguments
            )

        def stored_registration(self):

            return self.session.add.call_args.args[0]

        # ==================================
        # FULL NAME TESTS
        # ==================================

        def test_full_name_normalization(self):

            self.assertEqual(
                normalize_full_name(
                    "  Synthetic   Test User  "
                ),
                "Synthetic Test User"
            )

        def test_multilingual_names_supported(self):

            for name in (
                "Aarav Sharma",
                "José García",
                "आरव शर्मा",
                "李明"
            ):

                with self.subTest(name=name):

                    self.assertEqual(
                        normalize_full_name(name),
                        name
                    )

        def test_unicode_normalization(self):

            self.assertEqual(
                normalize_full_name("Jose\u0301"),
                "José"
            )

        def test_invalid_names_rejected(self):

            invalid_names = (
                None,
                "",
                "   ",
                "123456",
                "!!!",
                "A" * 121,
                "A" * 513,
                "Test\nUser",
                "Test\x00User",
                "Test\u200bUser"
            )

            for name in invalid_names:

                with self.assertRaises(
                    RegistrationValidationError
                ):

                    normalize_full_name(name)

        # ==================================
        # REGISTRATION CREATION TESTS
        # ==================================

        def test_successful_pending_registration(self):

            result = self.register()

            record = self.stored_registration()

            self.assertIsInstance(
                record,
                PendingRegistration
            )

            self.assertEqual(
                record.id,
                result.registration_id
            )

            self.assertEqual(
                record.full_name,
                "Synthetic Test User"
            )

            self.assertEqual(
                record.email,
                "customer@example.com"
            )

            self.assertEqual(
                record.phone_number,
                "+918123456789"
            )

            self.session.flush.assert_called_once()

            self.transaction.__exit__.assert_called_once_with(
                None, None, None
            )

        def test_normalized_contact_storage(self):

            self.register(
                full_name="  Synthetic   User ",
                email="CUSTOMER@EXAMPLE.COM",
                phone_number="+91 81234 56789"
            )

            record = self.stored_registration()

            self.assertEqual(
                record.full_name,
                "Synthetic User"
            )

            self.assertEqual(
                record.email,
                "customer@example.com"
            )

            self.assertEqual(
                record.phone_number,
                "+918123456789"
            )

        def test_registration_expiration(self):

            result = self.register()

            record = self.stored_registration()

            expected = (
                self.now + timedelta(minutes=30)
            )

            self.assertEqual(
                result.expires_at,
                expected
            )

            self.assertEqual(
                record.expires_at,
                expected
            )

        def test_configurable_registration_lifetime(self):

            settings = AuthSettings(
                otp_secret_key=SecretStr("a" * 64),
                registration_lifetime_seconds=1200
            )

            service = PendingRegistrationService(
                self.database,
                settings,
                self.rate_limiter
            )

            result = service.start_registration(
                full_name="Synthetic User",
                email="customer@example.com",
                phone_number="+918123456789",
                client_ip="192.0.2.10"
            )

            self.assertEqual(
                result.expires_at,
                self.now + timedelta(minutes=20)
            )

        def test_contacts_initially_unverified(self):

            self.register()

            record = self.stored_registration()

            self.assertIsNone(
                record.email_verified_at
            )

            self.assertIsNone(
                record.phone_verified_at
            )

            self.assertIsNone(
                record.consumed_at
            )

        def test_registration_token_hash_storage(self):

            result = self.register()

            record = self.stored_registration()

            tokens = TokenService()

            self.assertTrue(
                tokens.is_valid_token(
                    result.registration_token
                )
            )

            self.assertNotEqual(
                result.registration_token,
                record.registration_token_hash
            )

            self.assertTrue(
                tokens.verify_token(
                    result.registration_token,
                    record.registration_token_hash,
                    TokenPurpose.REGISTRATION
                )
            )

            self.assertFalse(
                tokens.verify_token(
                    result.registration_token,
                    record.registration_token_hash,
                    TokenPurpose.ACCESS
                )
            )

        def test_registration_token_not_in_repr(self):

            result = self.register()

            self.assertNotIn(
                result.registration_token,
                repr(result)
            )

        def test_unique_registration_credentials(self):

            first = self.register()

            second = self.register()

            self.assertNotEqual(
                first.registration_id,
                second.registration_id
            )

            self.assertNotEqual(
                first.registration_token,
                second.registration_token
            )

        # ==================================
        # INPUT AND RATE LIMIT TESTS
        # ==================================

        def test_invalid_email_rejected(self):

            with self.assertRaises(
                RegistrationValidationError
            ):

                self.register(
                    email="invalid-email"
                )

            self.database.transaction.assert_not_called()

        def test_invalid_phone_rejected(self):

            with self.assertRaises(
                RegistrationValidationError
            ):

                self.register(
                    phone_number="12345"
                )

            self.database.transaction.assert_not_called()

        def test_invalid_details_consume_ip_quota(self):

            with self.assertRaises(
                RegistrationValidationError
            ):

                self.register(full_name="")

            self.rate_limiter.reserve.assert_called_once_with([
                RateLimitRequest(
                    "registration_ip",
                    "192.0.2.10"
                )
            ])

        def test_ip_quota_failure_blocks_registration(self):

            self.rate_limiter.reserve.return_value = (
                RateLimitDecision(
                    allowed=False,
                    retry_after_seconds=45
                )
            )

            with self.assertRaises(
                RegistrationRateLimitError
            ) as captured:

                self.register()

            self.assertEqual(
                captured.exception.retry_after_seconds,
                45
            )

            self.database.transaction.assert_not_called()

        def test_contact_quota_failure_blocks_registration(self):

            self.rate_limiter.reserve.side_effect = [
                RateLimitDecision(allowed=True),
                RateLimitDecision(
                    allowed=False,
                    retry_after_seconds=60
                )
            ]

            with self.assertRaises(
                RegistrationRateLimitError
            ):

                self.register()

            self.database.transaction.assert_not_called()

        def test_contact_quotas_reserved_together(self):

            self.register(
                email="CUSTOMER@EXAMPLE.COM",
                phone_number="+91 81234 56789"
            )

            calls = (
                self.rate_limiter.reserve.call_args_list
            )

            self.assertEqual(
                len(calls),
                2
            )

            self.assertEqual(
                calls[1].args[0],
                [
                    RateLimitRequest(
                        "registration_email",
                        "customer@example.com"
                    ),
                    RateLimitRequest(
                        "registration_phone",
                        "+918123456789"
                    )
                ]
            )

        def test_commit_failure_does_not_return_token(self):

            self.transaction.__exit__.side_effect = (
                RuntimeError(
                    "Synthetic transaction failure"
                )
            )

            with self.assertRaises(RuntimeError):

                self.register()

        def test_validation_error_hides_private_input(self):

            private_value = "PRIVATE_INVALID_EMAIL"

            with self.assertRaises(
                RegistrationValidationError
            ) as captured:

                self.register(email=private_value)

            self.assertNotIn(
                private_value,
                str(captured.exception)
            )


    unittest.main(verbosity=2)