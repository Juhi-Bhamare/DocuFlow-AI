# DOCUFLOW AI - SECURE AUTHENTICATION TOKEN SERVICE

import hashlib
import hmac
import re
import secrets

from enum import Enum


# ==========================================
# 1. TOKEN SECURITY CONFIGURATION
# ==========================================

TOKEN_BYTES = 32
TOKEN_LENGTH = 64
TOKEN_HASH_LENGTH = 64

TOKEN_PATTERN = re.compile(r"[0-9a-f]{64}")

TOKEN_CONTEXT_VERSION = "docuflow-token-v1"


# ==========================================
# 2. AUTHENTICATION TOKEN TYPES
# ==========================================

class TokenPurpose(str, Enum):

    REGISTRATION = "registration"
    ACCESS = "access"
    REFRESH = "refresh"
    PASSWORD_RESET = "password_reset"


# ==========================================
# 3. CUSTOM EXCEPTION
# ==========================================

class TokenValidationError(ValueError):
    """Raised when authentication token input is invalid."""


# ==========================================
# 4. SECURE TOKEN SERVICE
# ==========================================

class TokenService:

    @staticmethod
    def generate_token() -> str:

        """Generate a cryptographically secure 256-bit token."""

        return secrets.token_hex(TOKEN_BYTES)

    @staticmethod
    def is_valid_token(token: str) -> bool:

        """Validate the token representation."""

        return (
            isinstance(token, str)
            and len(token) == TOKEN_LENGTH
            and TOKEN_PATTERN.fullmatch(token) is not None
        )

    @staticmethod
    def is_valid_hash(token_hash: str) -> bool:

        """Validate a stored SHA-256 token hash."""

        return (
            isinstance(token_hash, str)
            and len(token_hash) == TOKEN_HASH_LENGTH
            and TOKEN_PATTERN.fullmatch(token_hash) is not None
        )

    @staticmethod
    def validate_purpose(
        purpose: TokenPurpose
    ) -> None:

        if not isinstance(purpose, TokenPurpose):

            raise TokenValidationError(
                "Invalid authentication token purpose."
            )

    # ======================================
    # 5. SECURE TOKEN HASHING
    # ======================================

    def hash_token(
        self,
        token: str,
        purpose: TokenPurpose
    ) -> str:

        """Create a purpose-specific SHA-256 token hash."""

        self.validate_purpose(purpose)

        if not self.is_valid_token(token):

            raise TokenValidationError(
                "Invalid authentication token format."
            )

        # Domain separation ensures that the same
        # token produces different hashes for
        # different authentication purposes.

        payload = (
            f"{TOKEN_CONTEXT_VERSION}:"
            f"{purpose.value}:"
            f"{token}"
        ).encode("ascii")

        return hashlib.sha256(
            payload
        ).hexdigest()

    # ======================================
    # 6. SECURE TOKEN VERIFICATION
    # ======================================

    def verify_token(
        self,
        token: str,
        stored_hash: str,
        purpose: TokenPurpose
    ) -> bool:

        """Verify a token against its stored hash."""

        if not self.is_valid_hash(stored_hash):

            return False

        try:

            candidate_hash = self.hash_token(
                token,
                purpose
            )

        except TokenValidationError:

            return False

        return hmac.compare_digest(
            candidate_hash,
            stored_hash
        )


# ==========================================
# 7. AUTOMATED SECURITY TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from unittest.mock import patch


    class TokenServiceTests(unittest.TestCase):

        def setUp(self):

            self.service = TokenService()

            self.token = (
                self.service.generate_token()
            )

            self.purpose = TokenPurpose.ACCESS

            self.token_hash = (
                self.service.hash_token(
                    self.token,
                    self.purpose
                )
            )

        def test_token_generation(self):

            for _ in range(100):

                token = self.service.generate_token()

                self.assertEqual(len(token), 64)

                self.assertTrue(
                    self.service.is_valid_token(token)
                )

        def test_secure_random_generator_used(self):

            with patch(
                "secrets.token_hex",
                return_value="a" * 64
            ) as generator:

                token = self.service.generate_token()

                generator.assert_called_once_with(32)

                self.assertEqual(
                    token,
                    "a" * 64
                )

        def test_token_randomness_smoke_test(self):

            tokens = {
                self.service.generate_token()
                for _ in range(1000)
            }

            self.assertEqual(
                len(tokens),
                1000
            )

        def test_token_hash_format(self):

            self.assertEqual(
                len(self.token_hash),
                64
            )

            self.assertTrue(
                self.service.is_valid_hash(
                    self.token_hash
                )
            )

        def test_hash_differs_from_token(self):

            self.assertNotEqual(
                self.token,
                self.token_hash
            )

        def test_hash_is_deterministic(self):

            second_hash = self.service.hash_token(
                self.token,
                self.purpose
            )

            self.assertEqual(
                self.token_hash,
                second_hash
            )

        def test_expected_sha256_hash(self):

            token = "a" * 64

            payload = (
                "docuflow-token-v1:"
                "access:"
                + token
            ).encode("ascii")

            expected = hashlib.sha256(
                payload
            ).hexdigest()

            self.assertEqual(
                self.service.hash_token(
                    token,
                    TokenPurpose.ACCESS
                ),
                expected
            )

        def test_correct_token_verification(self):

            self.assertTrue(
                self.service.verify_token(
                    self.token,
                    self.token_hash,
                    self.purpose
                )
            )

        def test_incorrect_token_rejected(self):

            replacement = (
                "b" if self.token[0] == "a" else "a"
            )

            wrong_token = replacement + self.token[1:]

            self.assertFalse(
                self.service.verify_token(
                    wrong_token,
                    self.token_hash,
                    self.purpose
                )
            )

        def test_all_token_purposes_supported(self):

            for purpose in TokenPurpose:

                with self.subTest(purpose=purpose):

                    token_hash = self.service.hash_token(
                        self.token,
                        purpose
                    )

                    self.assertTrue(
                        self.service.verify_token(
                            self.token,
                            token_hash,
                            purpose
                        )
                    )

        def test_token_purpose_isolation(self):

            hashes = {
                self.service.hash_token(
                    self.token,
                    purpose
                )
                for purpose in TokenPurpose
            }

            self.assertEqual(
                len(hashes),
                len(TokenPurpose)
            )

        def test_access_token_cannot_verify_as_refresh(self):

            self.assertFalse(
                self.service.verify_token(
                    self.token,
                    self.token_hash,
                    TokenPurpose.REFRESH
                )
            )

        def test_registration_token_cannot_reset_password(self):

            registration_hash = self.service.hash_token(
                self.token,
                TokenPurpose.REGISTRATION
            )

            self.assertFalse(
                self.service.verify_token(
                    self.token,
                    registration_hash,
                    TokenPurpose.PASSWORD_RESET
                )
            )

        def test_invalid_token_formats_rejected(self):

            invalid_tokens = (
                None,
                123456,
                "",
                "a" * 63,
                "a" * 65,
                "g" * 64,
                "A" * 64,
                "a" * 64 + "\n",
                " " + "a" * 64
            )

            for token in invalid_tokens:

                with self.assertRaises(
                    TokenValidationError
                ):

                    self.service.hash_token(
                        token,
                        self.purpose
                    )

                self.assertFalse(
                    self.service.verify_token(
                        token,
                        self.token_hash,
                        self.purpose
                    )
                )

        def test_invalid_stored_hash_rejected(self):

            for stored_hash in (
                None,
                "",
                "invalid",
                "a" * 63,
                "a" * 65,
                "g" * 64
            ):

                self.assertFalse(
                    self.service.verify_token(
                        self.token,
                        stored_hash,
                        self.purpose
                    )
                )

        def test_invalid_purpose_rejected(self):

            for purpose in (
                None,
                "",
                "access",
                "unsupported",
                123
            ):

                with self.assertRaises(
                    TokenValidationError
                ):

                    self.service.hash_token(
                        self.token,
                        purpose
                    )

        def test_private_input_not_exposed(self):

            private_value = "PRIVATE_INVALID_TOKEN"

            with self.assertRaises(
                TokenValidationError
            ) as captured:

                self.service.hash_token(
                    private_value,
                    self.purpose
                )

            self.assertNotIn(
                private_value,
                str(captured.exception)
            )

        def test_timing_resistant_comparison_used(self):

            original_compare = hmac.compare_digest

            with patch(
                "hmac.compare_digest",
                wraps=original_compare
            ) as comparison:

                self.assertTrue(
                    self.service.verify_token(
                        self.token,
                        self.token_hash,
                        self.purpose
                    )
                )

                comparison.assert_called_once()


    unittest.main(verbosity=2)