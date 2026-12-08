# DOCUFLOW AI - SECURE OTP SERVICE

import hashlib
import hmac
import json
import re
import secrets

from uuid import UUID

from .email_service import (
    normalize_email,
    EmailValidationError
)

from .phone_service import (
    normalize_phone_number,
    PhoneValidationError
)


# ==========================================
# 1. OTP SECURITY CONFIGURATION
# ==========================================

OTP_LENGTH = 6

OTP_KEY_LENGTH = 32

OTP_DIGEST_LENGTH = 64

OTP_VALIDITY_SECONDS = 300

OTP_MAX_ATTEMPTS = 5

OTP_RESEND_COOLDOWN_SECONDS = 60

OTP_CONTEXT_VERSION = "docuflow-otp-v1"

OTP_PATTERN = re.compile(r"[0-9]{6}")

DIGEST_PATTERN = re.compile(r"[0-9a-f]{64}")

ALLOWED_CHANNELS = {
    "email",
    "sms"
}

ALLOWED_PURPOSES = {
    "registration",
    "password_reset",
    "email_change",
    "phone_change"
}


# ==========================================
# 2. CUSTOM EXCEPTIONS
# ==========================================

class OTPConfigurationError(ValueError):
    """Raised when OTP security configuration is invalid."""


class OTPValidationError(ValueError):
    """Raised when OTP input or context is invalid."""


# ==========================================
# 3. OTP SERVICE
# ==========================================

class OTPService:

    def __init__(self, secret_key: bytes):

        # Require a dedicated 256-bit secret key.

        if (
            type(secret_key) is not bytes
            or len(secret_key) != OTP_KEY_LENGTH
        ):

            raise OTPConfigurationError(
                "Invalid OTP security key."
            )

        self._secret_key = secret_key

    # ======================================
    # 4. SECURE OTP GENERATION
    # ======================================

    @staticmethod
    def generate_code() -> str:

        """Generate a cryptographically secure six-digit OTP."""

        number = secrets.randbelow(10 ** OTP_LENGTH)

        return f"{number:0{OTP_LENGTH}d}"

    # ======================================
    # 5. OTP FORMAT VALIDATION
    # ======================================

    @staticmethod
    def is_valid_code(code: str) -> bool:

        return (
            isinstance(code, str)
            and OTP_PATTERN.fullmatch(code) is not None
        )

    @staticmethod
    def is_valid_digest(digest: str) -> bool:

        return (
            isinstance(digest, str)
            and DIGEST_PATTERN.fullmatch(digest) is not None
        )

    # ======================================
    # 6. CHALLENGE CONTEXT VALIDATION
    # ======================================

    @staticmethod
    def validate_context(
        challenge_id: UUID,
        destination: str,
        purpose: str,
        channel: str
    ) -> None:

        if not isinstance(challenge_id, UUID):

            raise OTPValidationError(
                "Invalid verification challenge."
            )

        if (
            not isinstance(channel, str)
            or channel not in ALLOWED_CHANNELS
        ):

            raise OTPValidationError(
                "Unsupported verification channel."
            )

        if (
            not isinstance(purpose, str)
            or purpose not in ALLOWED_PURPOSES
        ):

            raise OTPValidationError(
                "Unsupported verification purpose."
            )

        # Account recovery and email changes require email;
        # phone changes require SMS. Registration permits both.
        if (
            (purpose in ("password_reset", "email_change") and channel != "email")
            or (purpose == "phone_change" and channel != "sms")
        ):
            raise OTPValidationError(
                "Unsupported verification combination."
            )

        # Require previously normalized destinations.

        try:

            if channel == "email":

                normalized = normalize_email(
                    destination
                )

            else:

                normalized = normalize_phone_number(
                    destination
                )

        except (
            EmailValidationError,
            PhoneValidationError
        ):

            raise OTPValidationError(
                "Invalid verification destination."
            ) from None

        if destination != normalized:

            raise OTPValidationError(
                "Verification destination must be normalized."
            )

    # ======================================
    # 7. PROTECT OTP USING HMAC-SHA256
    # ======================================

    def hash_code(
        self,
        code: str,
        challenge_id: UUID,
        destination: str,
        purpose: str,
        channel: str
    ) -> str:

        """Create a protected, context-bound OTP digest."""

        if not self.is_valid_code(code):

            raise OTPValidationError(
                "Invalid verification code format."
            )

        self.validate_context(
            challenge_id=challenge_id,
            destination=destination,
            purpose=purpose,
            channel=channel
        )

        # Bind the code to its exact verification context.
        # Structured serialization prevents ambiguous
        # concatenation of individual fields.

        payload = json.dumps(
            [
                OTP_CONTEXT_VERSION,
                str(challenge_id),
                destination,
                purpose,
                channel,
                code
            ],
            ensure_ascii=True,
            separators=(",", ":")
        ).encode("utf-8")

        return hmac.new(
            self._secret_key,
            payload,
            hashlib.sha256
        ).hexdigest()

    # ======================================
    # 8. VERIFY SUBMITTED OTP
    # ======================================

    def verify_code(
        self,
        code: str,
        stored_digest: str,
        challenge_id: UUID,
        destination: str,
        purpose: str,
        channel: str
    ) -> bool:

        """Verify an OTP against its stored digest."""

        if not self.is_valid_digest(stored_digest):

            return False

        try:

            candidate_digest = self.hash_code(
                code=code,
                challenge_id=challenge_id,
                destination=destination,
                purpose=purpose,
                channel=channel
            )

        except OTPValidationError:

            return False

        # Use timing-resistant digest comparison.

        return hmac.compare_digest(
            candidate_digest,
            stored_digest
        )


# ==========================================
# 9. AUTOMATED OTP SECURITY TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from unittest.mock import patch
    from uuid import uuid4


    class OTPServiceTests(unittest.TestCase):

        def setUp(self):

            self.service = OTPService(
                secrets.token_bytes(32)
            )

            self.challenge_id = uuid4()

            self.context = {
                "challenge_id": self.challenge_id,
                "destination": "customer@example.com",
                "purpose": "registration",
                "channel": "email"
            }

            self.code = "084296"

            self.digest = self.service.hash_code(
                code=self.code,
                **self.context
            )

        def test_secure_code_generation(self):

            for _ in range(100):

                code = self.service.generate_code()

                self.assertEqual(len(code), 6)

                self.assertTrue(
                    self.service.is_valid_code(code)
                )

        def test_leading_zero_preserved(self):

            with patch(
                "secrets.randbelow",
                return_value=42
            ):

                self.assertEqual(
                    self.service.generate_code(),
                    "000042"
                )

        def test_code_generation_boundaries(self):

            with patch(
                "secrets.randbelow",
                return_value=0
            ):

                self.assertEqual(
                    self.service.generate_code(),
                    "000000"
                )

            with patch(
                "secrets.randbelow",
                return_value=999999
            ):

                self.assertEqual(
                    self.service.generate_code(),
                    "999999"
                )

        def test_invalid_secret_keys_rejected(self):

            for key in (
                None,
                "",
                b"",
                b"a" * 31,
                b"a" * 33,
                "a" * 32
            ):

                with self.assertRaises(
                    OTPConfigurationError
                ):

                    OTPService(key)

        def test_digest_format(self):

            self.assertEqual(
                len(self.digest),
                64
            )

            self.assertTrue(
                self.service.is_valid_digest(
                    self.digest
                )
            )

        def test_correct_otp_verification(self):

            self.assertTrue(
                self.service.verify_code(
                    code=self.code,
                    stored_digest=self.digest,
                    **self.context
                )
            )

        def test_incorrect_otp_rejected(self):

            self.assertFalse(
                self.service.verify_code(
                    code="999999",
                    stored_digest=self.digest,
                    **self.context
                )
            )

        def test_digest_is_deterministic(self):

            second_digest = self.service.hash_code(
                code=self.code,
                **self.context
            )

            self.assertEqual(
                self.digest,
                second_digest
            )

        def test_different_secret_key_rejected(self):

            other_service = OTPService(
                secrets.token_bytes(32)
            )

            self.assertFalse(
                other_service.verify_code(
                    code=self.code,
                    stored_digest=self.digest,
                    **self.context
                )
            )

        def test_different_challenge_rejected(self):

            modified_context = {
                **self.context,
                "challenge_id": uuid4()
            }

            self.assertFalse(
                self.service.verify_code(
                    code=self.code,
                    stored_digest=self.digest,
                    **modified_context
                )
            )

        def test_different_destination_rejected(self):

            modified_context = {
                **self.context,
                "destination": "other@example.com"
            }

            self.assertFalse(
                self.service.verify_code(
                    code=self.code,
                    stored_digest=self.digest,
                    **modified_context
                )
            )

        def test_different_purpose_rejected(self):

            modified_context = {
                **self.context,
                "purpose": "password_reset"
            }

            self.assertFalse(
                self.service.verify_code(
                    code=self.code,
                    stored_digest=self.digest,
                    **modified_context
                )
            )

        def test_email_and_sms_context_isolation(self):

            sms_context = {
                **self.context,
                "channel": "sms",
                "destination": "+918123456789"
            }

            sms_digest = self.service.hash_code(
                code=self.code,
                **sms_context
            )

            self.assertNotEqual(
                self.digest,
                sms_digest
            )

            self.assertTrue(
                self.service.verify_code(
                    code=self.code,
                    stored_digest=sms_digest,
                    **sms_context
                )
            )

            self.assertFalse(
                self.service.verify_code(
                    code=self.code,
                    stored_digest=self.digest,
                    **sms_context
                )
            )

        def test_invalid_otp_formats_rejected(self):

            for code in (
                None,
                123456,
                "",
                "12345",
                "1234567",
                "12345a",
                " 123456",
                "123456\n",
                "\u0967\u0968\u0969\u096a\u096b\u096c"
            ):

                with self.assertRaises(
                    OTPValidationError
                ):

                    self.service.hash_code(
                        code=code,
                        **self.context
                    )

                self.assertFalse(
                    self.service.verify_code(
                        code=code,
                        stored_digest=self.digest,
                        **self.context
                    )
                )

        def test_invalid_digests_rejected(self):

            for digest in (
                None,
                "",
                "invalid",
                "a" * 63,
                "a" * 65,
                "g" * 64
            ):

                self.assertFalse(
                    self.service.verify_code(
                        code=self.code,
                        stored_digest=digest,
                        **self.context
                    )
                )

        def test_unsupported_channel_rejected(self):

            modified_context = {
                **self.context,
                "channel": "unsupported"
            }

            with self.assertRaises(
                OTPValidationError
            ):

                self.service.hash_code(
                    code=self.code,
                    **modified_context
                )

        def test_unsupported_purpose_rejected(self):

            modified_context = {
                **self.context,
                "purpose": "unsupported"
            }

            with self.assertRaises(
                OTPValidationError
            ):

                self.service.hash_code(
                    code=self.code,
                    **modified_context
                )

        def test_unnormalized_destination_rejected(self):

            modified_context = {
                **self.context,
                "destination": "CUSTOMER@EXAMPLE.COM"
            }

            with self.assertRaises(
                OTPValidationError
            ):

                self.service.hash_code(
                    code=self.code,
                    **modified_context
                )

        def test_invalid_challenge_identifier(self):

            modified_context = {
                **self.context,
                "challenge_id": "invalid"
            }

            with self.assertRaises(
                OTPValidationError
            ):

                self.service.hash_code(
                    code=self.code,
                    **modified_context
                )

        def test_sms_password_reset_rejected(self):

            modified_context = {
                **self.context,
                "channel": "sms",
                "destination": "+918123456789",
                "purpose": "password_reset"
            }

            with self.assertRaises(
                OTPValidationError
            ):

                self.service.hash_code(
                    code=self.code,
                    **modified_context
                )

        def test_private_input_not_exposed(self):

            private_value = "PRIVATE_INVALID_DESTINATION"

            modified_context = {
                **self.context,
                "destination": private_value
            }

            with self.assertRaises(
                OTPValidationError
            ) as captured:

                self.service.hash_code(
                    code=self.code,
                    **modified_context
                )

            self.assertNotIn(
                private_value,
                str(captured.exception)
            )


    class ContactChangeOTPTests(unittest.TestCase):

        def setUp(self):
            self.service = OTPService(b"a" * 32)
            self.code = "012345"
            self.email = dict(challenge_id=uuid4(), destination="customer@example.com", purpose="email_change", channel="email")
            self.phone = dict(challenge_id=uuid4(), destination="+918123456789", purpose="phone_change", channel="sms")

        def test_email_change_round_trip(self):
            digest = self.service.hash_code(self.code, **self.email)
            self.assertTrue(self.service.verify_code(self.code, digest, **self.email))

        def test_phone_change_round_trip(self):
            digest = self.service.hash_code(self.code, **self.phone)
            self.assertTrue(self.service.verify_code(self.code, digest, **self.phone))

        def test_email_change_sms_rejected(self):
            with self.assertRaises(OTPValidationError):
                self.service.hash_code(self.code, **{**self.phone, "purpose": "email_change"})

        def test_phone_change_email_rejected(self):
            with self.assertRaises(OTPValidationError):
                self.service.hash_code(self.code, **{**self.email, "purpose": "phone_change"})

        def test_email_change_purpose_isolation(self):
            digest = self.service.hash_code(self.code, **self.email)
            for purpose in ("registration", "password_reset"):
                with self.subTest(purpose=purpose):
                    context = {**self.email, "purpose": purpose}
                    self.assertFalse(self.service.verify_code(self.code, digest, **context))
                    other = self.service.hash_code(self.code, **context)
                    self.assertFalse(self.service.verify_code(self.code, other, **self.email))

        def test_phone_change_purpose_isolation(self):
            digest = self.service.hash_code(self.code, **self.phone)
            context = {**self.phone, "purpose": "registration"}
            self.assertFalse(self.service.verify_code(self.code, digest, **context))
            other = self.service.hash_code(self.code, **context)
            self.assertFalse(self.service.verify_code(self.code, other, **self.phone))

        def test_replacement_destination_isolation(self):
            for context, replacement in ((self.email, "other@example.com"), (self.phone, "+918765432109")):
                with self.subTest(channel=context["channel"]):
                    digest = self.service.hash_code(self.code, **context)
                    self.assertFalse(self.service.verify_code(self.code, digest, **{**context, "destination": replacement}))

        def test_contact_challenge_and_code_isolation(self):
            for context in (self.email, self.phone):
                with self.subTest(channel=context["channel"]):
                    digest = self.service.hash_code(self.code, **context)
                    self.assertFalse(self.service.verify_code(self.code, digest, **{**context, "challenge_id": uuid4()}))
                    self.assertFalse(self.service.verify_code("999999", digest, **context))

    unittest.main(verbosity=2)
