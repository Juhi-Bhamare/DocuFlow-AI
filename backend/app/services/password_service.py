# DOCUFLOW AI - SECURE PASSWORD SERVICE

import re
import unicodedata

from argon2 import PasswordHasher, extract_parameters
from argon2.low_level import Type

from argon2.exceptions import (
    HashingError,
    InvalidHashError,
    VerificationError
)


# ==========================================
# 1. PASSWORD SECURITY CONFIGURATION
# ==========================================

MIN_PASSWORD_LENGTH = 15
MAX_PASSWORD_LENGTH = 128

MEMORY_COST = 131072  # 128 MiB, expressed in KiB
TIME_COST = 3
PARALLELISM = 4
SALT_LENGTH = 16
HASH_LENGTH = 32

# Accept only the currently supported hashing profile.
# Prevent malformed hashes from requesting excessive
# memory or computation during verification.

HASH_PATTERN = re.compile(
    rf"\$argon2id\$v=19"
    rf"\$m={MEMORY_COST},t={TIME_COST},p={PARALLELISM}"
    r"\$[A-Za-z0-9+/]{22}"
    r"\$[A-Za-z0-9+/]{43}"
)


# ==========================================
# 2. CUSTOM EXCEPTIONS
# ==========================================

class PasswordValidationError(ValueError):
    """Raised when a password violates our password policy."""


class PasswordHashingError(RuntimeError):
    """Raised when secure password hashing fails."""


# ==========================================
# 3. PASSWORD VALIDATION
# ==========================================

def validate_password(password: str) -> str:

    if not isinstance(password, str):
        raise PasswordValidationError(
            "Password must be a string."
        )

    if len(password) > MAX_PASSWORD_LENGTH:
        raise PasswordValidationError(
            "Password must not exceed 128 characters."
        )

    # Normalize equivalent Unicode representations.
    # Do not remove spaces or change letter case.

    normalized = unicodedata.normalize(
        "NFC",
        password
    )

    if not (
        MIN_PASSWORD_LENGTH
        <= len(normalized)
        <= MAX_PASSWORD_LENGTH
    ):
        raise PasswordValidationError(
            "Password must contain 15 to 128 characters."
        )

    # Reject invalid Unicode sequences.

    try:
        normalized.encode("utf-8")

    except UnicodeEncodeError:
        raise PasswordValidationError(
            "Password contains invalid Unicode."
        ) from None

    return normalized


# ==========================================
# 4. PASSWORD HASHING SERVICE
# ==========================================

class PasswordService:

    def __init__(self):

        self._hasher = PasswordHasher(
            memory_cost=MEMORY_COST,
            time_cost=TIME_COST,
            parallelism=PARALLELISM,
            salt_len=SALT_LENGTH,
            hash_len=HASH_LENGTH,
            encoding="utf-8",
            type=Type.ID
        )

    def hash_password(self, password: str) -> str:

        """Validate and securely hash a new password."""

        normalized = validate_password(password)

        try:

            password_hash = self._hasher.hash(
                normalized
            )

        except HashingError:

            raise PasswordHashingError(
                "Unable to securely hash password."
            ) from None

        if not self.is_supported_hash(password_hash):

            raise PasswordHashingError(
                "Unsupported password hash generated."
            )

        return password_hash

    @staticmethod
    def is_supported_hash(password_hash: str) -> bool:

        """Check the supported hash format and parameters."""

        if not isinstance(password_hash, str):
            return False

        if len(password_hash) > 200:
            return False

        return HASH_PATTERN.fullmatch(
            password_hash
        ) is not None

    def verify_password(
        self,
        password: str,
        password_hash: str
    ) -> bool:

        """Verify a password without exposing credentials."""

        try:

            normalized = validate_password(password)

        except PasswordValidationError:

            return False

        # Reject unsupported or malformed hashes
        # before calling the Argon2 verification engine.

        if not self.is_supported_hash(password_hash):

            return False

        try:

            return self._hasher.verify(
                password_hash,
                normalized
            )

        except (VerificationError, InvalidHashError):

            return False


# ==========================================
# 5. AUTOMATED PASSWORD SECURITY TESTS
# ==========================================

if __name__ == "__main__":

    import unittest

    from unittest.mock import patch

    class PasswordServiceTests(unittest.TestCase):

        @classmethod
        def setUpClass(cls):

            cls.service = PasswordService()

            cls.password = (
                "Synthetic-DocuFlow-Test-2026!"
            )

            cls.password_hash = cls.service.hash_password(
                cls.password
            )

        def test_correct_password_verification(self):

            self.assertTrue(
                self.service.verify_password(
                    self.password,
                    self.password_hash
                )
            )

        def test_incorrect_password_rejected(self):

            self.assertFalse(
                self.service.verify_password(
                    "Incorrect-Synthetic-Password",
                    self.password_hash
                )
            )

        def test_unique_random_salts(self):

            second_hash = self.service.hash_password(
                self.password
            )

            self.assertNotEqual(
                self.password_hash,
                second_hash
            )

            self.assertTrue(
                self.service.verify_password(
                    self.password,
                    second_hash
                )
            )

            self.assertNotIn(
                self.password,
                second_hash
            )

        def test_selected_argon2id_parameters(self):

            parameters = extract_parameters(
                self.password_hash
            )

            self.assertEqual(
                parameters.type,
                Type.ID
            )

            self.assertEqual(
                parameters.memory_cost,
                131072
            )

            self.assertEqual(
                parameters.time_cost,
                3
            )

            self.assertEqual(
                parameters.parallelism,
                4
            )

            self.assertEqual(
                parameters.salt_len,
                16
            )

            self.assertEqual(
                parameters.hash_len,
                32
            )

        def test_minimum_password_length(self):

            password = "a" * 15

            password_hash = self.service.hash_password(
                password
            )

            self.assertTrue(
                self.service.verify_password(
                    password,
                    password_hash
                )
            )

        def test_maximum_password_length(self):

            password = "a" * 128

            password_hash = self.service.hash_password(
                password
            )

            self.assertTrue(
                self.service.verify_password(
                    password,
                    password_hash
                )
            )

        def test_invalid_password_lengths_and_types(self):

            for password in (
                "",
                "a" * 14,
                "a" * 129,
                None,
                123456789
            ):

                with self.subTest(password_type=type(password)):

                    with self.assertRaises(
                        PasswordValidationError
                    ):

                        self.service.hash_password(password)

                    self.assertFalse(
                        self.service.verify_password(
                            password,
                            self.password_hash
                        )
                    )

        def test_unicode_password_normalization(self):

            password = "DocuFlow-Cafe\u0301-नमस्ते-2026!"

            equivalent = unicodedata.normalize(
                "NFC",
                password
            )

            password_hash = self.service.hash_password(
                password
            )

            self.assertTrue(
                self.service.verify_password(
                    equivalent,
                    password_hash
                )
            )

        def test_password_whitespace_preserved(self):

            password = "  Synthetic-Password-2026!  "

            password_hash = self.service.hash_password(
                password
            )

            self.assertTrue(
                self.service.verify_password(
                    password,
                    password_hash
                )
            )

            self.assertFalse(
                self.service.verify_password(
                    password.strip(),
                    password_hash
                )
            )

        def test_invalid_unicode_rejected(self):

            password = "Synthetic-Password-\ud800"

            with self.assertRaises(
                PasswordValidationError
            ):

                self.service.hash_password(password)

        def test_invalid_hashes_rejected(self):

            for invalid_hash in (
                None,
                "",
                "INVALID_HASH",
                self.password_hash.replace(
                    "$argon2id$",
                    "$argon2i$"
                )
            ):

                self.assertFalse(
                    self.service.verify_password(
                        self.password,
                        invalid_hash
                    )
                )

        def test_excessive_hash_parameters_rejected(self):

            modified_hash = self.password_hash.replace(
                "m=131072",
                "m=999999999"
            )

            # Verify rejection without executing
            # an expensive Argon2 operation.

            with patch.object(
                PasswordHasher,
                "verify"
            ) as mocked_verify:

                self.assertFalse(
                    self.service.verify_password(
                        self.password,
                        modified_hash
                    )
                )

                mocked_verify.assert_not_called()


    unittest.main(verbosity=2)